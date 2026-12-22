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
from skywalking.utils.filter import sw_urlparse, sw_filter, sw_strip_userinfo


class TestFilter(unittest.TestCase):
    def test_url_parse(self):
        self.assertEqual(sw_urlparse('http://localhost:8080').geturl(), 'http://localhost:8080')
        self.assertEqual(sw_urlparse('https://localhost:8080').geturl(), 'https://localhost:8080')
        self.assertEqual(sw_urlparse('http://user:password@localhost:8080').geturl(), 'http://localhost:8080')
        self.assertEqual(sw_urlparse('https://user:password@localhost:8080').geturl(), 'https://localhost:8080')
        self.assertEqual(sw_urlparse('ws://user:password@localhost:8080/ws').geturl(), 'ws://localhost:8080/ws')
        self.assertEqual(sw_urlparse('wss://user:password@localhost:8080/ws').geturl(), 'wss://localhost:8080/ws')

    def test_url_parse_illegal_port(self):
        self.assertEqual(sw_urlparse('http://localhost:port/a').geturl(), 'http://localhost:port/a')
        self.assertEqual(sw_urlparse('http://user:password@localhost:port/a').geturl(), 'http://localhost:port/a')
        for password in ('pass/word', 'pass?word', 'pass#word', 'p@ss:w/rd'):
            url_param = sw_urlparse(f'http://user:{password}@localhost:8080/a')
            self.assertEqual(url_param.geturl(), 'http://localhost:8080/a')
            self.assertEqual(url_param.netloc, 'localhost:8080')
            self.assertEqual(url_param.path, '/a')

    def test_url_parse_never_raises(self):
        for url in ('http://localhost:%38%30/a@[x]', 'http://localhost:8080\\files/a@[x]', 'http://user:password@[x]/a'):
            self.assertNotIn('password', sw_urlparse(url).geturl())

    def test_strip_userinfo(self):
        for url in ('http://localhost:8080/a@b?c=d@e#f@g', 'http://localhost?a=b@c', 'http://[::1]:8080/a@b',
                    'http://[::1]', 'http://LocalHost:/', 'http://localhost:port/a', 'pulsar://host1:6650,host2:6650',
                    'http://localhost:80/a', 'file:///tmp/a@b', 'file:/tmp/a://b@c', 'data:text/plain,a://b@c', '/a@b', ''):
            self.assertEqual(sw_strip_userinfo(url), url)

        for userinfo in ('user:password', 'user', ':password', 'user:p%40ss%2Fword', 'user:p@ss', 'user:pass/word',
                         'user:pa?s#s'):
            for url in ('localhost:8080/a?b=c#d', '[::1]:8080/a', 'host1:6650,host2:6650'):
                self.assertEqual(sw_strip_userinfo(f'http://{userinfo}@{url}'), f'http://{url}')

        self.assertEqual(sw_strip_userinfo('//user:password@localhost/a@b'), '//localhost/a@b')
        # illegal and ambiguous, `word` is a part of the userinfo
        self.assertEqual(sw_strip_userinfo('http://user:pass/word@localhost/a@b'), 'http://b')

    def test_log_filter(self):
        from skywalking import config
        config.agent_log_reporter_safe_mode = True

        self.assertEqual(
            'user:password not in http://localhost:8080',
            sw_filter('user:password not in http://localhost:8080')
        )
        self.assertEqual(
            'user:password in http://localhost:8080',
            sw_filter('user:password in http://user:password@localhost:8080')
        )
        self.assertEqual(
            'http://localhost:8080 contains user:password',
            sw_filter('http://user:password@localhost:8080 contains user:password')
        )
        self.assertEqual(
            'DATETIMEhttp://localhost:8080 contains user:password',
            sw_filter('DATETIMEhttp://user:password@localhost:8080 contains user:password')
        )
        self.assertEqual(
            'GET http://localhost:8080/a@b and http://localhost failed',
            sw_filter('GET http://user:p@ss@w@localhost:8080/a@b and http://user:pass/word@localhost failed')
        )


if __name__ == '__main__':
    unittest.main()
