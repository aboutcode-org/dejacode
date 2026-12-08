#
# Copyright (c) nexB Inc. and others. All rights reserved.
# DejaCode is a trademark of nexB Inc.
# SPDX-License-Identifier: AGPL-3.0-only
# See https://github.com/aboutcode-org/dejacode for support or download.
# See https://aboutcode.org for more information about AboutCode FOSS projects.
#

# Python base image, pinned by digest
ARG PYTHON_IMAGE=python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e

# =============================================================================
# Builder stage: compiles the dependencies
# =============================================================================
FROM ${PYTHON_IMAGE} AS builder

# Build requirements of python-ldap
RUN apt-get update \
 && apt-get install --yes --no-install-recommends \
      build-essential \
      libldap2-dev \
      libsasl2-dev \
 && rm --recursive --force /var/lib/apt/lists/*

# Install the dependencies in a virtualenv
ENV VENV_LOCATION=/opt/dejacode/.venv
RUN python -m venv $VENV_LOCATION
COPY pyproject.toml /tmp/build/
COPY ./thirdparty/dist/ /tmp/build/thirdparty/dist/
RUN $VENV_LOCATION/bin/pip install \
      --find-links=/tmp/build/thirdparty/dist/ \
      --no-index \
      --no-cache-dir \
      /tmp/build

# =============================================================================
# Runtime stage
# =============================================================================
FROM ${PYTHON_IMAGE} AS runtime

LABEL org.opencontainers.image.source="https://github.com/aboutcode-org/dejacode"
LABEL org.opencontainers.image.description="DejaCode"
LABEL org.opencontainers.image.licenses="AGPL-3.0-only"

# App user and directories
ARG APP_UID=1000
ARG APP_GID=1000
ARG APP_NAME=dejacode
ARG APP_USER=app

ENV APP_DIR=/opt/$APP_NAME
ENV VENV_LOCATION=/opt/$APP_NAME/.venv

# Unbuffered stdout and stderr
ENV PYTHONUNBUFFERED=1
# Do not write .pyc files
ENV PYTHONDONTWRITEBYTECODE=1
# Make the codebase importable
ENV PYTHONPATH=$APP_DIR

# OS requirements
RUN apt-get update \
 && apt-get install --yes --no-install-recommends \
      libldap2 \
      libsasl2-2 \
      slapd \
      ldap-utils \
      libpq5 \
      wait-for-it \
 && rm --recursive --force /var/lib/apt/lists/* /tmp/* /var/tmp/*

# Create the app user
RUN groupadd --gid $APP_GID --system $APP_USER \
 && useradd --uid $APP_UID --gid $APP_GID --home-dir $APP_DIR --system --create-home $APP_USER \
 && chown $APP_USER:$APP_USER $APP_DIR \
 && mkdir --parents /var/$APP_NAME \
 && chown $APP_USER:$APP_USER /var/$APP_NAME

# Run as the app user
WORKDIR $APP_DIR
USER $APP_UID:$APP_GID

# Static and media directories
RUN mkdir --parents /var/$APP_NAME/static/ /var/$APP_NAME/media/

# Copy and activate the virtualenv from the builder stage
COPY --from=builder --chown=$APP_USER:$APP_USER $VENV_LOCATION $VENV_LOCATION
ENV PATH=$VENV_LOCATION/bin:$PATH

# Copy the codebase
COPY --chown=$APP_USER:$APP_USER . $APP_DIR
