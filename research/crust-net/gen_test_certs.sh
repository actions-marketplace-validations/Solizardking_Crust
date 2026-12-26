#!/bin/sh
# Generate a DISPOSABLE local test CA and a 127.0.0.1 leaf certificate at test
# runtime. Output goes to a caller-provided temporary directory and is never
# committed. These are test-only identities, not production secrets.
set -eu
OUT="$1"
mkdir -p "$OUT"
cd "$OUT"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -sha256 -days 2 \
  -subj "/CN=Crust Net P0 disposable test CA" \
  -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -keyout ca.key -out ca.pem 2>/dev/null
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -sha256 -days 2 \
  -subj "/CN=Crust Net P0 untrusted test CA" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -keyout other-ca.key -out other-ca.pem 2>/dev/null
# Leaf signed by the trusted test CA, SAN IP:127.0.0.1
openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -sha256 \
  -subj "/CN=127.0.0.1" -keyout leaf.key -out leaf.csr 2>/dev/null
printf "basicConstraints=CA:FALSE\nsubjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth\n" > leaf.ext
openssl x509 -req -in leaf.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 2 -sha256 \
  -extfile leaf.ext -out leaf.pem 2>/dev/null
# Leaf signed by the trusted CA but for a DIFFERENT IP (wrong identity).
openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -sha256 \
  -subj "/CN=127.0.0.2" -keyout wrongip.key -out wrongip.csr 2>/dev/null
printf "basicConstraints=CA:FALSE\nsubjectAltName=IP:127.0.0.2\nextendedKeyUsage=serverAuth\n" > wrongip.ext
openssl x509 -req -in wrongip.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 2 -sha256 \
  -extfile wrongip.ext -out wrongip.pem 2>/dev/null
rm -f ./*.csr ./*.ext ./*.srl
