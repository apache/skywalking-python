# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

ARG BASE_PYTHON_IMAGE
ARG BUILDER_PYTHON_IMAGE
FROM ${BASE_PYTHON_IMAGE} AS base

FROM ${BUILDER_PYTHON_IMAGE} AS builder
RUN pip install --upgrade pip
RUN pip install poetry
COPY ./ /tmp/
RUN make -C /tmp package
# This is a temporary workaround, see #11481
RUN pip wheel "psutil<=5.9.5" -w /tmp/dist/

FROM base AS final
# grpc, http or kafka
ARG SW_PYTHON_AGENT_PROTOCOL=grpc
COPY --from=builder /tmp/dist/*.whl /tmp/
RUN pip install --upgrade pip
# The extra has the library of the protocol. There is no grpc extra, as grpc is always installed, pip only prints a warning
RUN pip install /tmp/psutil*.whl "$(ls /tmp/apache_skywalking*.whl)[${SW_PYTHON_AGENT_PROTOCOL}]"
RUN rm /tmp/apache_skywalking*.whl /tmp/psutil*.whl
# Fail the build when the image can't load its protocol
RUN python -c "import skywalking.agent.protocol.${SW_PYTHON_AGENT_PROTOCOL}"
# So that the agent can be auto-started when container is started
ENTRYPOINT ["sw-python"]
