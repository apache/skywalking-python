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

from itertools import chain
from typing import Iterable, Tuple


def sw_many_parameters(vars_list: Iterable, max_len: int) -> Tuple[str, Iterable]:
    """
    Returns the parameters of an `executemany` as text, cut at `max_len`, and the rows to pass on to the driver.

    The rows may come from a generator, which gives each of them only once. So the driver must get the returned
    rows, where the ones read here are put back in front of the rest.
    """
    rows = iter(vars_list)
    read = []
    total_len = 0
    text_list = []

    for vars in rows:
        read.append(vars)
        text = f"[{','.join(str(v) for v in vars)}]"
        total_len += len(text)

        if total_len > max_len:
            text_list.append(f'{text[:max_len - total_len]}...')

            break

        text_list.append(text)

    return f"[{','.join(text_list)}]", chain(read, rows)
