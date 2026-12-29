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
import unittest
from unittest import mock

from aiohttp import ClientSession, web
from aiohttp.web_protocol import RequestHandler
from multidict import CIMultiDict, CIMultiDictProxy, MultiDict, MultiDictProxy

from skywalking import config, sampling
from skywalking.plugins import sw_aiohttp
from skywalking.trace.carrier import Carrier


class TestAiohttpClientHeaders(unittest.TestCase):
    def setUp(self):
        self._saved = (
            config.agent_name,
            config.agent_instance_name,
            config.agent_protocol,
            config.agent_profile_active,
        )
        config.agent_name = 'proxy-service'
        config.agent_instance_name = 'proxy-instance'
        config.agent_protocol = 'grpc'
        config.agent_profile_active = False

        self.addCleanup(setattr, ClientSession, '_request', ClientSession._request)
        self.addCleanup(setattr, RequestHandler, '_handle_request', RequestHandler._handle_request)

    def tearDown(self):
        (
            config.agent_name,
            config.agent_instance_name,
            config.agent_protocol,
            config.agent_profile_active,
        ) = self._saved

    def _run_stubbed_request(self, headers=None):
        sent_headers = []
        segments = []

        async def fake_request(this, method, str_or_url, **kwargs):
            sent_headers.append(kwargs.get('headers'))
            return mock.Mock(status=200)

        async def run():
            async with ClientSession() as session:
                return await session.get('http://provider:9091/users', headers=headers)

        with mock.patch('skywalking.trace.context.agent') as agent, \
                mock.patch.object(sampling, 'sampling_service', None), \
                mock.patch.object(ClientSession, '_request', fake_request), \
                mock.patch.object(RequestHandler, '_handle_request', RequestHandler._handle_request):
            agent.is_segment_queue_full.return_value = False
            agent.archive_segment.side_effect = segments.append
            sw_aiohttp.install()
            asyncio.run(run())

        return sent_headers[0], segments[0].spans[0]

    def test_readonly_multidict_proxy_headers(self):
        for proxy in (
            CIMultiDictProxy(CIMultiDict([('X-Custom', 'a'), ('X-Custom', 'b')])),
            MultiDictProxy(MultiDict([('X-Custom', 'a'), ('X-Custom', 'b')])),
        ):
            with self.subTest(proxy_type=type(proxy).__name__):
                sent, span = self._run_stubbed_request(headers=proxy)
                self.assertEqual(sent.getall('X-Custom'), ['a', 'b'])
                self.assertEqual(len(sent.getall('sw8')), 1)
                self.assertEqual(span.peer, 'provider:9091')
                self.assertNotIn('sw8', proxy)

    def _run_two_stubbed_requests(self, headers):
        sent_headers = []
        segments = []

        async def fake_request(this, method, str_or_url, **kwargs):
            sent_headers.append(kwargs.get('headers'))
            return mock.Mock(status=200)

        async def run():
            async with ClientSession() as session:
                await session.get('http://provider:9091/first', headers=headers)
                await session.get('http://provider:9091/second', headers=headers)

        with mock.patch('skywalking.trace.context.agent') as agent, \
                mock.patch.object(sampling, 'sampling_service', None), \
                mock.patch.object(ClientSession, '_request', fake_request), \
                mock.patch.object(RequestHandler, '_handle_request', RequestHandler._handle_request):
            agent.is_segment_queue_full.return_value = False
            agent.archive_segment.side_effect = segments.append
            sw_aiohttp.install()
            asyncio.run(run())

        return sent_headers

    def test_reused_multidict_headers_are_not_mutated(self):
        for headers in (
            CIMultiDict([('Authorization', 'Bearer tok'), ('X-Custom', '1')]),
            MultiDict([('Authorization', 'Bearer tok'), ('X-Custom', '1')]),
        ):
            with self.subTest(headers_type=type(headers).__name__):
                original_items = list(headers.items())
                sent_headers = self._run_two_stubbed_requests(headers)

                self.assertEqual(list(headers.items()), original_items)
                self.assertNotIn('sw8', headers)
                self.assertEqual(len(sent_headers[0].getall('sw8')), 1)
                self.assertEqual(len(sent_headers[1].getall('sw8')), 1)
                self.assertNotEqual(sent_headers[0]['sw8'], sent_headers[1]['sw8'])

    def test_existing_carrier_headers_are_replaced_not_duplicated(self):
        stale_sw8 = Carrier(
            trace_id='stale-trace',
            segment_id='stale-seg',
            span_id='0',
            service='upstream-service',
            service_instance='upstream-inst',
            endpoint='/upstream',
            client_address='proxy:8080',
        ).val

        cases = (
            ('dict', {'X-Trace-Keep': 'yes', 'SW8': stale_sw8, 'SW8-Correlation': 'stale'}),
            ('CIMultiDict', CIMultiDict([('X-Trace-Keep', 'yes'), ('SW8', stale_sw8), ('sw8', stale_sw8)])),
            ('CIMultiDictProxy', CIMultiDictProxy(CIMultiDict([('X-Trace-Keep', 'yes'), ('sw8', stale_sw8)]))),
            ('tuples', [('X-Trace-Keep', 'yes'), ('X-Trace-Keep', 'also'), ('SW8', stale_sw8)]),
        )

        for name, incoming in cases:
            with self.subTest(headers_type=name):
                sent, span = self._run_stubbed_request(headers=incoming)
                sw8_values = sent.getall('sw8')
                self.assertEqual(len(sw8_values), 1)
                self.assertNotEqual(sw8_values[0], stale_sw8)
                self.assertEqual(len(sent.getall('sw8-correlation')), 1)
                self.assertEqual(sent['X-Trace-Keep'], 'yes')

                extracted = Carrier()
                extracted.val = sw8_values[0]
                self.assertTrue(extracted.is_valid)
                self.assertEqual(extracted.service, 'proxy-service')
                self.assertEqual(extracted.endpoint, '/users')
                self.assertEqual(extracted.span_id, str(span.sid))

    def test_none_headers_creates_carrier_headers(self):
        sent, _ = self._run_stubbed_request(headers=None)
        self.assertEqual(len(sent.getall('sw8')), 1)
        self.assertEqual(len(sent.getall('sw8-correlation')), 1)

    def test_proxy_forwarding_request_headers_end_to_end(self):
        segments = []
        proxy_received = []
        backend_received = []

        async def run():
            async def backend_handler(request):
                backend_received.append(request.headers.copy())
                return web.Response(text='ok')

            backend_app = web.Application()
            backend_app.router.add_get('/backend', backend_handler)
            backend_runner = web.AppRunner(backend_app)
            await backend_runner.setup()
            backend_site = web.TCPSite(backend_runner, '127.0.0.1', 0)
            await backend_site.start()
            backend_port = backend_site._server.sockets[0].getsockname()[1]

            async def proxy_handler(request):
                proxy_received.append(request.headers.copy())
                # Forwarding request.headers (a read-only CIMultiDictProxy) is the standard proxy pattern
                async with ClientSession() as session:
                    async with session.get(
                        f'http://127.0.0.1:{backend_port}/backend',
                        headers=request.headers,
                    ) as resp:
                        return web.Response(status=resp.status, text=await resp.text())

            proxy_app = web.Application()
            proxy_app.router.add_get('/proxy', proxy_handler)
            proxy_runner = web.AppRunner(proxy_app)
            await proxy_runner.setup()
            proxy_site = web.TCPSite(proxy_runner, '127.0.0.1', 0)
            await proxy_site.start()
            proxy_port = proxy_site._server.sockets[0].getsockname()[1]

            try:
                async with ClientSession() as client:
                    async with client.get(
                        f'http://127.0.0.1:{proxy_port}/proxy',
                        headers={'X-Forwarded-Flag': 'keep'},
                    ) as resp:
                        return resp.status, await resp.text()
            finally:
                await proxy_runner.cleanup()
                await backend_runner.cleanup()

        with mock.patch('skywalking.trace.context.agent') as agent, \
                mock.patch.object(sampling, 'sampling_service', None):
            agent.is_segment_queue_full.return_value = False
            agent.archive_segment.side_effect = segments.append
            sw_aiohttp.install()
            status, body = asyncio.run(run())

        self.assertEqual(status, 200)
        self.assertEqual(body, 'ok')
        self.assertEqual(len(proxy_received), 1)
        self.assertEqual(len(backend_received), 1)
        self.assertEqual(backend_received[0].getall('X-Forwarded-Flag'), ['keep'])

        proxy_sw8 = proxy_received[0].getall('sw8')
        backend_sw8 = backend_received[0].getall('sw8')
        self.assertEqual(len(proxy_sw8), 1)
        self.assertEqual(len(backend_sw8), 1)
        self.assertNotEqual(backend_sw8[0], proxy_sw8[0])

        proxy_carrier = Carrier()
        proxy_carrier.val = proxy_sw8[0]
        backend_carrier = Carrier()
        backend_carrier.val = backend_sw8[0]
        self.assertTrue(proxy_carrier.is_valid)
        self.assertTrue(backend_carrier.is_valid)
        self.assertEqual(backend_carrier.trace_id, proxy_carrier.trace_id)
        self.assertEqual(backend_carrier.service, 'proxy-service')
        self.assertEqual(backend_carrier.endpoint, '/backend')
        self.assertEqual(backend_carrier.span_id, '1')


if __name__ == '__main__':
    unittest.main()
