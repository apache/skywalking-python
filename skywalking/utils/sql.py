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

from typing import Callable, Iterable, Tuple


def sw_many_parameters(vars_list: Iterable, max_len: int) -> Tuple[Iterable, Callable[[], str]]:
    """
    Returns the rows to pass on to the driver, and a function for the text of the ones it has read, cut at `max_len`.

    Each row is read only when the driver asks for it, since a generator may reuse one object for all rows.
    """
    text_list = []

    def read():
        total_len = 0
        for row in vars_list:
            if total_len <= max_len:
                text = f"[{','.join(str(v) for v in row)}]" if isinstance(row, Iterable) else str(row)
                total_len += len(text)
                text_list.append(text if total_len <= max_len else f'{text[:max_len - total_len]}...')
            yield row

    return read(), lambda: f"[{','.join(text_list)}]"
