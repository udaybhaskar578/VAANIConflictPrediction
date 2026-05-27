FROM public.ecr.aws/lambda/python:3.12

# Build tools needed to compile pyswisseph from source
RUN dnf install -y gcc gcc-c++ make && dnf clean all

WORKDIR /build

# Copy workspace packages in dependency order
COPY packages/ephemeris   ./packages/ephemeris
COPY packages/vedic-engine ./packages/vedic-engine
COPY packages/scoring      ./packages/scoring
COPY packages/mcp-server   ./packages/mcp-server

COPY config/ ./config/

# Install local packages in dependency order (no network workspace resolution needed)
RUN pip install --no-cache-dir ./packages/ephemeris
RUN pip install --no-cache-dir ./packages/vedic-engine
RUN pip install --no-cache-dir ./packages/scoring
RUN pip install --no-cache-dir ./packages/mcp-server

# Copy installed site-packages and config into Lambda task root
RUN cp -r /build/config ${LAMBDA_TASK_ROOT}/config

# Lambda handler: mcp_server.transport.lambda_handler.handler
CMD ["mcp_server.transport.lambda_handler.handler"]
