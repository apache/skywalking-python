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

import re
import traceback
from urllib.parse import urlparse

from skywalking import config


def sw_strip_userinfo(url: str) -> str:
    # Removes `user:password@` from a url and keeps the rest untouched, never raises on an illegal url
    scheme = re.match(r'\s*([\w+.-]+:)?//', url)
    if not scheme:
        return url

    rest = url[scheme.end():]
    authority = re.split(r'[/?#]', rest, maxsplit=1)[0]
    userinfo, at, host = authority.rpartition('@')
    if not re.fullmatch(r'(\[.*\]|[^:]*)(:\d*)?', host):
        # not a host[:port], an unescaped `/`, `?` or `#` in the password may have cut the authority short.
        # No client can request such a url, so drop everything up to the last `@` rather than report a part of it
        userinfo, at, _ = rest.rpartition('@')

    return f'{scheme.group()}{rest[len(userinfo) + len(at):]}'


def sw_urlparse(url):
    # Removes basic auth credentials from netloc
    try:
        url_param = urlparse(url)
        safe_netloc = f"{url_param.hostname}{f':{str(url_param.port)}' if url_param.port else ''}"
        return url_param._replace(netloc=safe_netloc)
    except ValueError:  # illegal url, e.g. the port is not a number
        pass

    # clients are more tolerant than urlparse, so never fail their request because of a url we can't parse
    try:
        return urlparse(sw_strip_userinfo(url))
    except ValueError:
        return urlparse('')


def sw_filter(target: str):
    # Remove user:pw from any valid full urls
    # this filter is disabled by default due to perf impact
    if config.agent_log_reporter_safe_mode:
        # the second part covers unescaped `@` in the userinfo, the last one before the host ends it
        return re.sub(r'://(.*?)@([^\s/?#@]*@)*', r'://', target)
    return target


def sw_traceback():
    stack_trace = traceback.format_exc(limit=config.agent_cause_exception_depth)

    return sw_filter(target=stack_trace)
