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

from skywalking import config, sampling
from skywalking.protocol.language_agent.Tracing_pb2 import SegmentReference
from skywalking.trace.carrier import Carrier, SW8CorrelationCarrier
from skywalking.trace.context import SpanContext
from skywalking.trace.segment import SegmentRef
from skywalking.trace.span import EntrySpan, NoopSpan
from skywalking.utils.lang import b64encode


def _make_sw8(trace_id='trace-1', segment_id='seg-1', span_id='0', service='svc',
              service_instance='inst', endpoint='/ep', client_address='127.0.0.1:8080'):
    return '-'.join([
        '1',
        b64encode(trace_id),
        b64encode(segment_id),
        span_id,
        b64encode(service),
        b64encode(service_instance),
        b64encode(endpoint),
        b64encode(client_address),
    ])


class TestCarrierParsing(unittest.TestCase):
    def test_valid_sw8_round_trip(self):
        outgoing = Carrier(
            trace_id='trace-1',
            segment_id='seg-1',
            span_id='42',
            service='svc',
            service_instance='inst',
            endpoint='/users',
            client_address='127.0.0.1:8080',
        )
        incoming = Carrier()
        incoming.val = outgoing.val

        self.assertTrue(incoming.is_valid)
        self.assertIs(incoming.is_suppressed, False)
        self.assertEqual(incoming.trace_id, 'trace-1')
        self.assertEqual(incoming.segment_id, 'seg-1')
        self.assertEqual(incoming.span_id, '42')
        self.assertEqual(incoming.service, 'svc')
        self.assertEqual(incoming.service_instance, 'inst')
        self.assertEqual(incoming.endpoint, '/users')
        self.assertEqual(incoming.client_address, '127.0.0.1:8080')

        ref = SegmentRef(incoming)
        self.assertEqual(ref.span_id, 42)

    def test_empty_and_none_sw8_not_valid_and_not_suppressed(self):
        for val in (None, ''):
            carrier = Carrier()
            carrier.val = val
            self.assertFalse(carrier.is_valid)
            self.assertIs(carrier.is_suppressed, False)

    def test_noop_injected_sw8_is_suppressed(self):
        carrier = Carrier()
        carrier.val = NoopSpan().inject().val
        self.assertFalse(carrier.is_valid)
        self.assertIs(carrier.is_suppressed, True)

    def test_malformed_sw8_headers_do_not_raise_and_clear_fields(self):
        valid_b64 = b64encode('ok')
        malformed_values = [
            'malformed',
            '1-a-b-0-c-d-e-f',
            '1-abc-abc-0-abc-abc-abc-abc',
            '1-////-////-0-////-////-////-////',
            '1-é-b-0-c-d-e-f',
            f'1-{valid_b64}-{valid_b64}-0-{valid_b64}-{valid_b64}-{valid_b64}-a',
            12345,
            b'1-a-b-0-c-d-e-f',
        ]
        for raw in malformed_values:
            with self.subTest(raw=raw):
                carrier = Carrier()
                carrier.val = raw
                self.assertFalse(carrier.is_valid)
                self.assertIs(carrier.is_suppressed, True)
                self.assertEqual(carrier.trace_id, '')
                self.assertEqual(carrier.segment_id, '')
                self.assertEqual(carrier.span_id, '')
                self.assertEqual(carrier.service, '')
                self.assertEqual(carrier.service_instance, '')
                self.assertEqual(carrier.endpoint, '')
                self.assertEqual(carrier.client_address, '')

    def test_reusing_carrier_with_malformed_or_empty_val_clears_stale_fields(self):
        carrier = Carrier()
        carrier.val = _make_sw8()
        self.assertTrue(carrier.is_valid)

        carrier.val = '1-a-b-0-c-d-e-f'
        self.assertFalse(carrier.is_valid)
        self.assertEqual(carrier.trace_id, '')

        carrier.val = _make_sw8()
        self.assertTrue(carrier.is_valid)

        carrier.val = ''
        self.assertFalse(carrier.is_valid)
        self.assertIs(carrier.is_suppressed, False)
        self.assertEqual(carrier.trace_id, '')

    def test_invalid_span_id_rejected(self):
        invalid_span_ids = [
            '',
            '-1',
            'abc',
            '²',
            '½',
            '一',
            '١',
            '1' * 5000,
            '2147483648',
            '99999999999',
        ]
        for span_id in invalid_span_ids:
            with self.subTest(via='header', span_id=span_id[:16]):
                carrier = Carrier()
                carrier.val = _make_sw8(span_id=span_id)
                self.assertFalse(carrier.is_valid)
                self.assertIs(carrier.is_suppressed, True)
            with self.subTest(via='init', span_id=span_id[:16]):
                carrier = Carrier(
                    trace_id='t', segment_id='s', span_id=span_id,
                    service='svc', service_instance='inst',
                    endpoint='/ep', client_address='127.0.0.1:80',
                )
                self.assertFalse(carrier.is_valid)

    def test_boundary_valid_span_ids(self):
        for span_id in ('0', '2147483647'):
            with self.subTest(span_id=span_id):
                carrier = Carrier()
                carrier.val = _make_sw8(span_id=span_id)
                self.assertTrue(carrier.is_valid)
                ref = SegmentRef(carrier)
                pb_ref = SegmentReference(parentSpanId=ref.span_id)
                self.assertEqual(pb_ref.parentSpanId, int(span_id))

    def test_none_field_in_carrier_is_valid_does_not_raise(self):
        carrier = Carrier(
            trace_id='t', segment_id='s', span_id='0',
            service='svc', service_instance='inst',
            endpoint='/ep', client_address=None,
        )
        self.assertFalse(carrier.is_valid)


class TestCorrelationCarrierParsing(unittest.TestCase):
    def test_valid_correlation_round_trip(self):
        outgoing = SW8CorrelationCarrier()
        outgoing.correlation = {'k1': 'v1', 'k2': 'v2'}

        incoming = SW8CorrelationCarrier()
        incoming.val = outgoing.val
        self.assertEqual(incoming.correlation, {'k1': 'v1', 'k2': 'v2'})

    def test_malformed_correlation_entries_skipped_without_raising(self):
        malformed_values = [
            None,
            '',
            'nocolon',
            'a:b',
            'abc:def',
            '////:////',
            'é:b',
            12345,
            b'a:b',
        ]
        for raw in malformed_values:
            with self.subTest(raw=raw):
                cc = SW8CorrelationCarrier()
                cc.val = raw
                self.assertEqual(cc.correlation, {})

    def test_mixed_valid_and_malformed_correlation_preserves_valid(self):
        good1 = ':'.join([b64encode('k1'), b64encode('v1')])
        good2 = ':'.join([b64encode('k2'), b64encode('v2')])
        cc = SW8CorrelationCarrier()
        cc.val = ','.join([good1, 'a:b', '////:////', 'nocolon', good2])
        self.assertEqual(cc.correlation, {'k1': 'v1', 'k2': 'v2'})

    def test_resetting_correlation_val_clears_previous_entries(self):
        cc = SW8CorrelationCarrier()
        cc.val = ':'.join([b64encode('k1'), b64encode('v1')])
        self.assertEqual(cc.correlation, {'k1': 'v1'})
        cc.val = ''
        self.assertEqual(cc.correlation, {})


class TestEntrySpanWithMalformedHeaders(unittest.TestCase):
    def _extract_entry_span(self, headers):
        carrier = Carrier()
        for item in carrier:
            if item.key in headers:
                item.val = headers[item.key]

        segments = []
        with mock.patch('skywalking.trace.context.agent') as mock_agent, \
                mock.patch.object(config, 'agent_profile_active', False), \
                mock.patch.object(sampling, 'sampling_service', None):
            mock_agent.is_segment_queue_full.return_value = False
            mock_agent.archive_segment.side_effect = segments.append
            span = SpanContext().new_entry_span(op='/health', carrier=carrier)
            with span:
                pass
        return span, segments

    def test_malformed_sw8_headers_do_not_crash_entry_span(self):
        bad_headers = [
            '1-a-b-0-c-d-e-f',
            '1-////-////-0-////-////-////-////',
            '1-é-b-0-c-d-e-f',
            _make_sw8(span_id='²'),
            _make_sw8(span_id='½'),
            _make_sw8(span_id='1' * 5000),
            _make_sw8(span_id='2147483648'),
        ]
        for header in bad_headers:
            with self.subTest(header=header[:24]):
                span, segments = self._extract_entry_span({'sw8': header})
                self.assertIsInstance(span, NoopSpan)
                self.assertEqual(segments, [])

    def test_valid_sw8_with_malformed_correlation_still_traces(self):
        span, segments = self._extract_entry_span({
            'sw8': _make_sw8(trace_id='trace-ok', span_id='3'),
            'sw8-correlation': 'a:b,////:////',
        })
        self.assertIsInstance(span, EntrySpan)
        self.assertEqual(len(segments), 1)
        self.assertEqual(len(span.refs), 1)
        self.assertEqual(span.refs[0].trace_id, 'trace-ok')
        self.assertEqual(span.refs[0].span_id, 3)
        self.assertEqual(span.context.get_correlation('a'), None)


if __name__ == '__main__':
    unittest.main()
