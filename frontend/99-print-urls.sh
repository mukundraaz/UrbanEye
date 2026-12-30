#!/bin/sh
set -eu

FRONTEND_URL="${FRONTEND_URL:-http://localhost:5173}"
BACKEND_URL="${BACKEND_URL:-http://localhost:8000}"

echo "============================================================"
echo "Urban Eye Frontend URL : ${FRONTEND_URL}"
echo "Urban Eye Backend URL  : ${BACKEND_URL}"
echo "Urban Eye API Docs     : ${BACKEND_URL}/docs"
echo "============================================================"
