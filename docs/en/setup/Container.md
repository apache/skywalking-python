# Apache SkyWalking Python Agent dockerfile and images

**Docker images are not official ASF releases but provided for convenience. Recommended usage is always to build the
source**

This image hosts the SkyWalking Python agent package on top of official Python base images (full & slim) providing support from 
Python 3.10 - 3.14.

### Known Limitations
- **Python 3.14**: greenlet/gevent profiling is not supported yet (greenlet does not have 3.14 wheels). Thread-based profiling works normally.

## How to use this image

The images are hosted at [Docker Hub](https://hub.docker.com/r/apache/skywalking-python).

The images come with protocol variants(gRPC, Kafka, HTTP) and base Python variants(Full, Slim).

A protocol variant has the library which its protocol needs. The agent uses gRPC by default in every variant,
so set `SW_AGENT_PROTOCOL` to `http` or `kafka` to use one of these protocols.

**The HTTP and Kafka variants of 1.0.1 to 1.4.0 miss this library**, and the agent does not start with their protocol.
Install it in your own image:

```dockerfile
FROM apache/skywalking-python:1.4.0-kafka-py3.14-slim

RUN pip install "apache-skywalking[kafka]==1.4.0"
```

### Build your Python application image on top of this image

Start by pulling the `skywalking-python` image as the base of your application image.
Refer to [Docker Hub](https://hub.docker.com/r/apache/skywalking-python) for the list of tags available.

```dockerfile
FROM apache/skywalking-python:1.1.0-grpc-py3.10

# ... build your Python application
```

You could start your Python application with `CMD`. The Python image already sets an entry point `ENTRYPOINT ["sw-python"]`.

For example - `CMD ['run', '-p', 'gunicorn', 'app.wsgi']` 
**`-p` is always needed when using with Gunicorn/uWSGI** -> This will be translated to `sw-python run -p gunicorn app.wsgi`

You don't need to care about enabling the SkyWalking Python agent manually, 
it should be adopted and bootstrapped automatically through the `sw-python` CLI.

[Environment variables](Configuration.md) should be provided to customize the agent behavior.

### Build an image from the dockerfile 

Provide the following arguments to build your own image from the dockerfile.

```text
BASE_PYTHON_IMAGE # the Python base image to build upon
BUILDER_PYTHON_IMAGE # the Python image to build the agent from the source with, a full variant of the same Python version
SW_PYTHON_AGENT_PROTOCOL # agent protocol - grpc/ http/ kafka
```
