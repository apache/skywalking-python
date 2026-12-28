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

import asyncio
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from skywalking import config, sampling
from skywalking.plugins import sw_asyncpg

SQL = 'INSERT INTO t VALUES ($1)'
STATE = SimpleNamespace(query=SQL)


def fake_modules():
    # the driver is not installed for the unit tests, the names of the arguments are the ones of asyncpg
    class Protocol:
        async def bind(self, state, args, portal_name, timeout):
            return args

        async def bind_execute(self, state, args, portal_name, limit, return_extra, timeout):
            return args

        async def bind_execute_many(self, state, args, portal_name, timeout, return_rows=False):
            # asyncpg encodes each row when it draws it, so a copy is what it would send
            return [tuple(row) for row in args]

        async def query(self, query, timeout):
            return query

    class Connection:
        def __init__(self, protocol, transport, loop, addr, config, params):
            self._protocol = protocol
            self._addr = addr
            self._params = params

    protocol = SimpleNamespace(Protocol=Protocol)
    return {
        'asyncpg': SimpleNamespace(Connection=Connection, protocol=protocol),
        'asyncpg.protocol': protocol,
    }


class TestAsyncPGPlugin(unittest.TestCase):
    def run_plugin(self, method, *args, addr=('localhost', 5432), max_length=0, segments=None, **kwargs):
        # returns the exit span and what reached the driver
        segments = [] if segments is None else segments
        with mock.patch('skywalking.trace.context.agent') as agent, \
                mock.patch.dict(sys.modules, fake_modules()), \
                mock.patch.object(config, 'plugin_sql_parameters_max_length', max_length), \
                mock.patch.object(sampling, 'sampling_service', None):
            agent.is_segment_queue_full.return_value = False
            agent.archive_segment.side_effect = segments.append
            sw_asyncpg.install()
            asyncpg = sys.modules['asyncpg']
            protocol = asyncpg.protocol.Protocol()
            asyncpg.Connection(protocol, None, None, addr, None, SimpleNamespace(database='test'))
            result = asyncio.run(getattr(protocol, method)(*args, **kwargs))

        return segments[0].spans[0], result

    def test_arguments_by_keyword(self):
        # the way asyncpg calls its protocol since 0.29
        for method, args, kwargs in (
                ('bind_execute', (1,), {'limit': 0, 'return_extra': False}),
                ('bind_execute_many', [(1,), (2,)], {'return_rows': False}),
        ):
            with self.subTest(method=method):
                span, result = self.run_plugin(method, state=STATE, args=args, portal_name='', timeout=None, **kwargs)
                self.assertEqual(result, args)
                self.assertEqual(span.tags['db.statement'].val, SQL)
                self.assertEqual(span.tags['db.instance'].val, 'test')

    def test_arguments_by_position(self):
        for method, args, rest in (
                ('bind', (1,), ('', None)),
                ('bind_execute', (1,), ('', 0, False, None)),
                ('bind_execute_many', [(1,), (2,)], ('', None)),
        ):
            with self.subTest(method=method):
                span, result = self.run_plugin(method, STATE, args, *rest)
                self.assertEqual(result, args)
                self.assertEqual(span.tags['db.statement'].val, SQL)

        span, result = self.run_plugin('query', SQL, None)
        self.assertEqual(result, SQL)
        self.assertEqual(span.tags['db.statement'].val, SQL)

    def test_executemany_passes_every_row(self):
        expected = [(i,) for i in range(20)]
        for max_length in (0, 8, 512):
            with self.subTest(max_length=max_length):
                _, result = self.run_plugin('bind_execute_many', STATE, (row for row in expected), '', None,
                                            max_length=max_length)
                self.assertEqual(result, expected)

    def test_executemany_with_a_reused_row(self):
        def rows():
            row = [0]
            for i in range(5):
                row[0] = i
                yield row

        for max_length in (0, 8, 40):
            with self.subTest(max_length=max_length):
                span, result = self.run_plugin('bind_execute_many', STATE, rows(), '', None, max_length=max_length)
                self.assertEqual(result, [(0,), (1,), (2,), (3,), (4,)])
        self.assertEqual(span.tags['db.sql.parameters'][0].val, '[[0],[1],[2],[3],[4]]')

    def test_failed_executemany_keeps_the_parameters(self):
        def failing_rows():
            yield (0,)
            raise ValueError

        segments = []
        with self.assertRaises(ValueError):
            self.run_plugin('bind_execute_many', STATE, failing_rows(), '', None, max_length=40, segments=segments)
        self.assertEqual(segments[0].spans[0].tags['db.sql.parameters'][0].val, '[[0]]')

    def test_sql_parameters(self):
        span, _ = self.run_plugin('bind_execute', STATE, ('a', 1), '', 0, False, None, max_length=512)
        self.assertEqual(span.tags['db.sql.parameters'][0].val, '[a,1]')
        span, _ = self.run_plugin('bind_execute_many', STATE, [(0,), (1,), (2,)], '', None, max_length=8)
        self.assertEqual(span.tags['db.sql.parameters'][0].val, '[[0],[1],[2...]')

    def test_peer(self):
        for addr, peer in (
                (('localhost', 5432), 'localhost:5432'),
                ('/tmp/.s.PGSQL.5432', '/tmp/.s.PGSQL.5432'),
        ):
            with self.subTest(addr=addr):
                span, _ = self.run_plugin('query', SQL, None, addr=addr)
                self.assertEqual(span.peer, peer)


if __name__ == '__main__':
    unittest.main()
