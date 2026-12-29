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
from unittest.mock import patch

from skywalking import config
from skywalking.agent import agent
from skywalking.trace.context import SpanContext


class TestIgnoreRegex(unittest.TestCase):
    def setUp(self):
        self._saved = (
            config.agent_ignore_suffix,
            config.agent_trace_ignore_path,
            config.plugin_http_ignore_method,
            config.plugin_grpc_ignored_methods,
        )

    def tearDown(self):
        (
            config.agent_ignore_suffix,
            config.agent_trace_ignore_path,
            config.plugin_http_ignore_method,
            config.plugin_grpc_ignored_methods,
        ) = self._saved
        config.finalize_regex()

    def test_empty_ignore_suffix_does_not_ignore_all_paths(self):
        config.agent_ignore_suffix = ''
        config.agent_trace_ignore_path = ''
        config.finalize_regex()

        self.assertIsNone(config.RE_IGNORE_PATH.match('/api/users'))
        self.assertIsNone(config.RE_IGNORE_PATH.match('/index.html'))
        self.assertIsNone(config.RE_IGNORE_PATH.match('MySQL/execute'))
        with patch.object(agent, 'is_segment_queue_full', return_value=False):
            self.assertIsNone(SpanContext.ignore_check('/api/users'))

    def test_trailing_or_empty_items_in_ignore_suffix(self):
        config.agent_trace_ignore_path = ''
        for value in ('.jpg, .png,', '.jpg,,.png'):
            config.agent_ignore_suffix = value
            config.finalize_regex()
            self.assertIsNotNone(config.RE_IGNORE_PATH.match('/logo.jpg'))
            self.assertIsNotNone(config.RE_IGNORE_PATH.match('/icon.png'))
            self.assertIsNone(config.RE_IGNORE_PATH.match('/api/users'))
            self.assertIsNone(config.RE_IGNORE_PATH.match('/index.html'))

        config.agent_ignore_suffix = ' , '
        config.finalize_regex()
        self.assertIsNone(config.RE_IGNORE_PATH.match('/api/users'))

    def test_empty_ignore_suffix_with_trace_ignore_path(self):
        config.agent_ignore_suffix = ''
        config.agent_trace_ignore_path = '/health, /metrics,'
        config.finalize_regex()

        self.assertIsNotNone(config.RE_IGNORE_PATH.match('/health'))
        self.assertIsNotNone(config.RE_IGNORE_PATH.match('/metrics'))
        self.assertIsNone(config.RE_IGNORE_PATH.match('/api/users'))
        self.assertIsNone(config.RE_IGNORE_PATH.match('/index.html'))
        self.assertIsNone(config.RE_IGNORE_PATH.match('/health/live'))
        self.assertIsNone(config.RE_IGNORE_PATH.match(''))

    def test_http_ignore_method_anchors_all_alternatives(self):
        config.plugin_http_ignore_method = 'GET,HEAD,OPTIONS'
        config.finalize_regex()

        for ignored in ('GET', 'get', 'HEAD', 'head', 'OPTIONS', 'options'):
            self.assertIsNotNone(config.ignore_http_method_check(ignored), ignored)

        for traced in ('GET_CUSTOM', 'HEAD_CUSTOM', 'POST', 'DELETE', 'PUT'):
            self.assertIsNone(config.ignore_http_method_check(traced), traced)

    def test_http_ignore_method_empty_items_and_escaping(self):
        config.plugin_http_ignore_method = 'GET,,POST,'
        config.finalize_regex()

        self.assertIsNotNone(config.ignore_http_method_check('GET'))
        self.assertIsNotNone(config.ignore_http_method_check('POST'))
        self.assertIsNone(config.ignore_http_method_check('DELETE'))
        self.assertIsNone(config.ignore_http_method_check('PUT'))

        config.plugin_http_ignore_method = ' , '
        config.finalize_regex()
        self.assertIsNone(config.ignore_http_method_check('GET'))

        config.plugin_http_ignore_method = 'G.T'
        config.finalize_regex()
        self.assertIsNone(config.ignore_http_method_check('GET'))
        self.assertIsNotNone(config.ignore_http_method_check('G.T'))

    def test_grpc_ignored_methods_anchors_and_escapes_all_alternatives(self):
        config.plugin_grpc_ignored_methods = '/package.Service/Method1,/package.Service/Method2'
        config.finalize_regex()

        for ignored in (
            '/package.Service/Method1',
            '/package.Service/Method2',
            '/PACKAGE.SERVICE/METHOD1',
        ):
            self.assertIsNotNone(config.ignore_grpc_method_check(ignored), ignored)

        for traced in (
            '/package.Service/Method10',
            '/package.Service/Method1Async',
            '/packageXService/Method1',
            '/packageXService/Method2',
            '/package.Service/Method3',
        ):
            self.assertIsNone(config.ignore_grpc_method_check(traced), traced)

    def test_grpc_ignored_methods_three_entries_and_empty_items(self):
        config.plugin_grpc_ignored_methods = '/pkg.Svc/Get,/pkg.Svc/List,/pkg.Svc/Delete'
        config.finalize_regex()

        self.assertIsNotNone(config.ignore_grpc_method_check('/pkg.Svc/Get'))
        self.assertIsNotNone(config.ignore_grpc_method_check('/pkg.Svc/List'))
        self.assertIsNotNone(config.ignore_grpc_method_check('/pkg.Svc/Delete'))
        self.assertIsNone(config.ignore_grpc_method_check('/pkg.Svc/GetById'))
        self.assertIsNone(config.ignore_grpc_method_check('/pkg.Svc/ListUsers'))

        config.plugin_grpc_ignored_methods = '/pkg.Svc/Get,,/pkg.Svc/List,'
        config.finalize_regex()
        self.assertIsNotNone(config.ignore_grpc_method_check('/pkg.Svc/Get'))
        self.assertIsNotNone(config.ignore_grpc_method_check('/pkg.Svc/List'))
        self.assertIsNone(config.ignore_grpc_method_check('/pkg.Svc/Create'))

        config.plugin_grpc_ignored_methods = ' , '
        config.finalize_regex()
        self.assertIsNone(config.ignore_grpc_method_check('/pkg.Svc/Get'))


if __name__ == '__main__':
    unittest.main()
