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
from skywalking.plugins import sw_psycopg, sw_psycopg2
from skywalking.utils.sql import sw_many_parameters

SQL = 'INSERT INTO t VALUES (%s)'


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.rows = None

    def execute(self, query, vars=None):
        self.rows = [vars]

    def executemany(self, query, vars_list):
        # the drivers encode each row when they draw it, so a copy is what they would send
        self.rows = [tuple(row) for row in vars_list]


class FakeAsyncCursor(FakeCursor):
    async def execute(self, query, vars=None):
        super().execute(query, vars)

    async def executemany(self, query, vars_list):
        super().executemany(query, vars_list)


class FakeConnection:
    # connected without a `host`, so libpq doesn't list it in the parameters, but it knows where it is connected to
    def __init__(self, cursor_class=FakeCursor):
        self.cursor_class = cursor_class
        self.info = SimpleNamespace(host='/tmp', port=5432, dbname='test', get_parameters=self.get_dsn_parameters)

    @staticmethod
    def get_dsn_parameters():
        return {'port': '5432', 'dbname': 'test'}

    def cursor(self):
        return self.cursor_class(self)


async def fake_async_connect():
    return FakeConnection(FakeAsyncCursor)


def fake_modules():
    # the drivers are not installed for the unit tests
    return {
        'psycopg': SimpleNamespace(
            connect=FakeConnection,
            Connection=SimpleNamespace(connect=FakeConnection),
            AsyncConnection=SimpleNamespace(connect=fake_async_connect),
        ),
        'psycopg2': SimpleNamespace(connect=FakeConnection),
    }


def reused_row(count):
    row = [0]
    for i in range(count):
        row[0] = i
        yield row


def run_sync(module, method, *args):
    cursor = sys.modules[module].connect().cursor()
    getattr(cursor, method)(*args)
    return cursor


async def run_async(module, method, *args):
    cursor = (await sys.modules[module].AsyncConnection.connect()).cursor()
    await getattr(cursor, method)(*args)
    return cursor


DRIVERS = (('psycopg', False), ('psycopg', True), ('psycopg2', False))


class TestPostgreSQLPlugins(unittest.TestCase):
    @staticmethod
    def run_plugin(module, is_async, method, make_args, max_length, segments):
        with mock.patch('skywalking.trace.context.agent') as agent, \
                mock.patch.dict(sys.modules, fake_modules()), \
                mock.patch.object(config, 'plugin_sql_parameters_max_length', max_length), \
                mock.patch.object(sampling, 'sampling_service', None):
            agent.is_segment_queue_full.return_value = False
            agent.archive_segment.side_effect = segments.append
            sw_psycopg.install()
            sw_psycopg2.install()
            if is_async:
                return asyncio.run(run_async(module, method, *make_args()))
            return run_sync(module, method, *make_args())

    def run_all(self, method, make_args, max_length=0):
        # returns the exit span and the rows which reached the driver, for each of the drivers
        results = []
        for module, is_async in DRIVERS:
            with self.subTest(module=module, is_async=is_async, method=method, max_length=max_length):
                segments = []
                cursor = self.run_plugin(module, is_async, method, make_args, max_length, segments)
                results.append((segments[0].spans[0], cursor.rows))

        self.assertEqual(len(results), 3)
        return results

    def test_connection_without_host(self):
        for method, make_args in (
                ('execute', lambda: (SQL, (1,))),
                ('executemany', lambda: (SQL, [(1,)])),
        ):
            for span, rows in self.run_all(method, make_args):
                self.assertEqual(span.peer, '/tmp:5432')
                self.assertEqual(span.tags['db.instance'].val, 'test')
                self.assertEqual(rows, [(1,)])

    def test_executemany_passes_every_row(self):
        expected = [(i,) for i in range(20)]
        for make_args in (lambda: (SQL, list(expected)), lambda: (SQL, (row for row in expected))):
            for max_length, text in ((0, None), (8, '[[0],[1],[2...]'), (512, None)):
                for span, rows in self.run_all('executemany', make_args, max_length):
                    self.assertEqual(rows, expected)
                    if text:
                        self.assertEqual(span.tags['db.sql.parameters'][0].val, text)


    def test_executemany_with_a_reused_row(self):
        for span, rows in self.run_all('executemany', lambda: (SQL, reused_row(5)), 40):
            self.assertEqual(rows, [(0,), (1,), (2,), (3,), (4,)])
            self.assertEqual(span.tags['db.sql.parameters'][0].val, '[[0],[1],[2],[3],[4]]')

    def test_failed_executemany_keeps_the_parameters(self):
        def failing_rows():
            yield (0,)
            raise ValueError

        def run():
            with self.assertRaises(ValueError):
                self.run_plugin(module, is_async, 'executemany', lambda: (SQL, failing_rows()), 40, segments)

        for module, is_async in DRIVERS:
            with self.subTest(module=module, is_async=is_async):
                segments = []
                run()
                self.assertEqual(segments[0].spans[0].tags['db.sql.parameters'][0].val, '[[0]]')


class TestManyParameters(unittest.TestCase):
    def test_reads_a_row_only_when_asked(self):
        source = iter([(i,) for i in range(20)])
        rows, text = sw_many_parameters(source, 8)
        self.assertEqual(text(), '[]')
        self.assertEqual(next(rows), (0,))
        self.assertEqual(text(), '[[0]]')
        self.assertEqual(next(source), (1,))
        self.assertEqual(list(rows), [(i,) for i in range(2, 20)])
        self.assertEqual(text(), '[[0],[2],[3...]')

    def test_no_rows(self):
        rows, text = sw_many_parameters([], 8)
        self.assertEqual(list(rows), [])
        self.assertEqual(text(), '[]')

    def test_row_which_is_not_a_sequence(self):
        # the driver is the one to refuse it
        rows, text = sw_many_parameters([1, 2], 8)
        self.assertEqual(list(rows), [1, 2])
        self.assertEqual(text(), '[1,2]')


if __name__ == '__main__':
    unittest.main()
