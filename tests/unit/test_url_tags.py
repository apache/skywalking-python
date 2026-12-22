#
# Licensed to the Apache Software Foundation (ASF) under one or more
# contributor license agreements.  See the NOTICE file distributed with
# this work for additional information regarding copyright ownership.
# The ASF licenses this file to You under the Apache License, Version 2.0
# (the "License"); you may not use this file except in compliance with
# the License.  You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

import unittest
from unittest import mock
from urllib.request import OpenerDirector, Request

from skywalking import sampling
from skywalking.plugins import sw_urllib_request
from skywalking.plugins.sw_celery import get_safe_broker


class TestUrllibRequest(unittest.TestCase):
    def open(self, url):
        # returns the exit span reported for the url, and the request which reached the real `open`
        segments, requests = [], []

        def fake_open(this, fullurl, data=None, timeout=None):
            requests.append(fullurl)
            return mock.Mock(code=200)

        with mock.patch('skywalking.trace.context.agent') as agent, \
                mock.patch.object(OpenerDirector, 'open', fake_open), \
                mock.patch.object(sampling, 'sampling_service', None):
            agent.is_segment_queue_full.return_value = False
            agent.archive_segment.side_effect = segments.append
            sw_urllib_request.install()
            OpenerDirector().open(url)

        return segments[0].spans[0], requests[0]

    def test_userinfo_is_removed(self):
        for userinfo in ('user:password', 'user:p%40ssword', 'user:pass/word'):
            url = f'http://{userinfo}@localhost:8080/a?b=c'
            for target in (url, Request(url)):
                span, request = self.open(target)
                self.assertEqual(span.op, '/a')
                self.assertEqual(span.peer, 'localhost:8080')
                self.assertEqual(span.tags['http.url'].val, 'http://localhost:8080/a?b=c')
                self.assertEqual(request.full_url, url)  # the request itself must stay untouched

    def test_reused_request_behind_proxy(self):
        request = Request('http://user:password@localhost:8080/a')
        request.set_proxy('proxy:3128', 'http')  # what ProxyHandler does, the selector becomes the full url
        span, _ = self.open(request)
        self.assertEqual(span.op, '/a')
        self.assertEqual(span.peer, 'localhost:8080')

    def test_request_is_sent_when_url_cannot_be_parsed(self):
        # urllib decodes the port and accepts this url, urlparse does not
        url = 'http://localhost:%38%30/a@[x]'
        _, request = self.open(url)
        self.assertEqual(request.full_url, url)

    def test_url_without_userinfo(self):
        span, _ = self.open('http://localhost:8080/a@b?c=d@e')
        self.assertEqual(span.op, '/a@b')
        self.assertEqual(span.peer, 'localhost:8080')
        self.assertEqual(span.tags['http.url'].val, 'http://localhost:8080/a@b?c=d@e')


class TestCeleryBroker(unittest.TestCase):
    def test_userinfo_is_removed(self):
        for broker_url, expected in (
                ('redis://:password@localhost:6379/0', 'redis://localhost:6379/0'),
                ('amqp://user:p%40ss@localhost:5672//', 'amqp://localhost:5672//'),
                ('sqs://key:sec%2Fret@', 'sqs://'),
                ('amqp://a:b@host1:5672;amqp://c:d@host2:5672', 'amqp://host1:5672;amqp://host2:5672'),
                ('amqp://a:b@host1; amqp://c:d@host2', 'amqp://host1; amqp://host2'),
                (['amqp://a:b@host1', 'amqp://c:d@host2'], 'amqp://host1;amqp://host2'),
                ('amqp://user:pass;word@localhost', 'amqp://localhost'),
                ('memory://', 'memory://'),
                (None, None),
        ):
            self.assertEqual(get_safe_broker(broker_url), expected)


if __name__ == '__main__':
    unittest.main()
