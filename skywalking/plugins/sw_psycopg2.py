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

from skywalking import Layer, Component, config
from skywalking.trace.context import get_context
from skywalking.trace.tags import TagDbType, TagDbInstance, TagDbStatement, TagDbSqlParameters
from skywalking.utils.sql import sw_many_parameters

link_vector = ['https://www.psycopg.org/']
support_matrix = {
    'psycopg2-binary': {
        '>=3.10': ['2.9.*'],
    }
}
note = """"""


def install():
    import wrapt  # psycopg2 is read-only C extension objects so they need to be proxied
    import psycopg2

    class ProxyCursor(wrapt.ObjectProxy):
        def __init__(self, cur):
            wrapt.ObjectProxy.__init__(self, cur)

            self._self_cur = cur

        def __enter__(self):
            return ProxyCursor(wrapt.ObjectProxy.__enter__(self))

        def execute(self, query, vars=None):
            info = self.connection.info
            peer = f'{info.host}:{info.port}'

            with get_context().new_exit_span(op='PostgreSQL/Psycopg/execute', peer=peer,
                                             component=Component.Psycopg) as span:
                span.layer = Layer.Database

                span.tag(TagDbType('PostgreSQL'))
                span.tag(TagDbInstance(info.dbname))
                span.tag(TagDbStatement(query))

                if config.plugin_sql_parameters_max_length and vars is not None:
                    text = ','.join(str(v) for v in vars)

                    if len(text) > config.plugin_sql_parameters_max_length:
                        text = f'{text[:config.plugin_sql_parameters_max_length]}...'

                    span.tag(TagDbSqlParameters(f'[{text}]'))

                return self._self_cur.execute(query, vars)

        def executemany(self, query, vars_list):
            info = self.connection.info
            peer = f'{info.host}:{info.port}'

            with get_context().new_exit_span(op='PostgreSQL/Psycopg/executemany', peer=peer,
                                             component=Component.Psycopg) as span:
                span.layer = Layer.Database

                span.tag(TagDbType('PostgreSQL'))
                span.tag(TagDbInstance(info.dbname))
                span.tag(TagDbStatement(query))

                if not config.plugin_sql_parameters_max_length:
                    return self._self_cur.executemany(query, vars_list)

                vars_list, text = sw_many_parameters(vars_list, config.plugin_sql_parameters_max_length)
                try:
                    return self._self_cur.executemany(query, vars_list)
                finally:
                    span.tag(TagDbSqlParameters(text()))

        def callproc(self, procname, parameters=None):
            info = self.connection.info
            peer = f'{info.host}:{info.port}'

            with get_context().new_exit_span(op='PostgreSQL/Psycopg/callproc', peer=peer,
                                             component=Component.Psycopg) as span:
                span.layer = Layer.Database
                args = f"({'' if not parameters else ','.join(parameters)})"

                span.tag(TagDbType('PostgreSQL'))
                span.tag(TagDbInstance(info.dbname))
                span.tag(TagDbStatement(procname + args))

                return self._self_cur.callproc(procname, parameters)

    class ProxyConnection(wrapt.ObjectProxy):
        def __init__(self, conn):
            wrapt.ObjectProxy.__init__(self, conn)

            self._self_conn = conn

        def __enter__(self):
            return ProxyConnection(wrapt.ObjectProxy.__enter__(self))

        def cursor(self, *args, **kwargs):
            return ProxyCursor(self._self_conn.cursor(*args, **kwargs))

    def connect(*args, **kwargs):
        return ProxyConnection(_connect(*args, **kwargs))

    _connect = psycopg2.connect
    psycopg2.connect = connect

    try:  # try to instrument register_type which will fail if it gets a wrapped cursor or connection
        from psycopg2._psycopg import register_type as _register_type

        def register_type(c, conn_or_curs=None):
            if isinstance(conn_or_curs, ProxyConnection):
                conn_or_curs = conn_or_curs._self_conn
            elif isinstance(conn_or_curs, ProxyCursor):
                conn_or_curs = conn_or_curs._self_cur

            return _register_type(c, conn_or_curs)

        try:
            import psycopg2._ipaddress

            if psycopg2._ipaddress.register_type is _register_type:
                psycopg2._ipaddress.register_type = register_type

        except Exception:
            pass

        try:
            import psycopg2._ipaddress

            if psycopg2._json.register_type is _register_type:
                psycopg2._json.register_type = register_type

        except Exception:
            pass

        try:
            import psycopg2._ipaddress

            if psycopg2._range.register_type is _register_type:
                psycopg2._range.register_type = register_type

        except Exception:
            pass

        try:
            import psycopg2._ipaddress

            if psycopg2.extensions.register_type is _register_type:
                psycopg2.extensions.register_type = register_type

        except Exception:
            pass

    except Exception:
        pass
