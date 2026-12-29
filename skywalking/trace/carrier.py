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

from typing import List

from skywalking import config
from skywalking.utils.lang import b64encode, b64decode

# SegmentReference.parentSpanId in Tracing.proto is a signed 32-bit integer (int32).
_MAX_SPAN_ID = 2**31 - 1


def _is_valid_span_id(span_id) -> bool:
    if not isinstance(span_id, str) or not span_id.isascii() or not span_id.isdigit():
        return False
    try:
        return int(span_id) <= _MAX_SPAN_ID
    except ValueError:
        return False


class CarrierItem(object):
    def __init__(self, key: str = '', val: str = ''):
        self.key = key  # type: str
        self.val = val  # type: str

    @property
    def key(self):
        return self.__key

    @key.setter
    def key(self, key: str):
        self.__key = key

    @property
    def val(self):
        return self.__val

    @val.setter
    def val(self, val: str):
        self.__val = val


class Carrier(CarrierItem):
    def __init__(self, trace_id: str = '', segment_id: str = '', span_id: str = '', service: str = '',
                 service_instance: str = '', endpoint: str = '', client_address: str = '',
                 correlation: dict = None):  # pyre-ignore
        super(Carrier, self).__init__(key='sw8')
        self.__val = None
        self.trace_id = trace_id  # type: str
        self.segment_id = segment_id  # type: str
        self.span_id = span_id  # type: str
        self.service = service  # type: str
        self.service_instance = service_instance  # type: str
        self.endpoint = endpoint  # type: str
        self.client_address = client_address  # type: str
        self.correlation_carrier = SW8CorrelationCarrier()
        self.items = [self.correlation_carrier, self]  # type: List[CarrierItem]
        self.__iter_index = 0  # type: int
        if correlation is not None:
            self.correlation_carrier.correlation = correlation

    @property
    def val(self) -> str:
        return '-'.join([
            '1',
            b64encode(self.trace_id),
            b64encode(self.segment_id),
            self.span_id,
            b64encode(self.service),
            b64encode(self.service_instance),
            b64encode(self.endpoint),
            b64encode(self.client_address),
        ])

    @val.setter
    def val(self, val: str):
        self.__val = val
        self.trace_id = ''
        self.segment_id = ''
        self.span_id = ''
        self.service = ''
        self.service_instance = ''
        self.endpoint = ''
        self.client_address = ''
        if not val or not isinstance(val, str):
            return
        parts = val.split('-')
        if len(parts) != 8 or not _is_valid_span_id(parts[3]):
            return
        try:
            trace_id = b64decode(parts[1])
            segment_id = b64decode(parts[2])
            service = b64decode(parts[4])
            service_instance = b64decode(parts[5])
            endpoint = b64decode(parts[6])
            client_address = b64decode(parts[7])
        except ValueError:  # binascii.Error, UnicodeDecodeError, or non-ASCII base64 input
            return
        self.trace_id = trace_id
        self.segment_id = segment_id
        self.span_id = parts[3]
        self.service = service
        self.service_instance = service_instance
        self.endpoint = endpoint
        self.client_address = client_address

    @property
    def is_valid(self):
        # type: () -> bool
        return bool(self.trace_id) and \
               bool(self.segment_id) and \
               bool(self.service) and \
               bool(self.service_instance) and \
               bool(self.endpoint) and \
               bool(self.client_address) and \
               _is_valid_span_id(self.span_id)

    @property
    def is_suppressed(self):  # if is invalid from previous set, ignored or suppressed status propagation downstream
        return bool(self.__val and not self.is_valid)

    def __iter__(self):
        self.__iter_index = 0
        return self

    def __next__(self):
        if self.__iter_index >= len(self.items):
            raise StopIteration
        n = self.items[self.__iter_index]
        self.__iter_index += 1
        return n


class SW8CorrelationCarrier(CarrierItem):
    def __init__(self):
        super(SW8CorrelationCarrier, self).__init__(key='sw8-correlation')
        self.correlation = {}  # type: dict

    @property
    def val(self) -> str:
        if self.correlation is None or len(self.correlation) == 0:
            return ''

        return ','.join([
            f'{b64encode(k)}:{b64encode(v)}'
            for k, v in self.correlation.items()
        ])

    @val.setter
    def val(self, val: str):
        self.__val = val
        self.correlation = {}
        if not val or not isinstance(val, str):
            return
        for per in val.split(','):
            if len(self.correlation) > config.correlation_element_max_number:
                break
            parts = per.split(':')
            if len(parts) != 2:
                continue
            try:
                key = b64decode(parts[0])
                value = b64decode(parts[1])
            except ValueError:  # binascii.Error, UnicodeDecodeError, or non-ASCII base64 input
                continue
            self.correlation[key] = value
