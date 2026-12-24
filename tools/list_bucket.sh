#!/bin/sh
# List the publisher's bucket, one UTM zone at a time, anonymously.
#   tools/list_bucket.sh <listing_dir>
# Writes <listing_dir>/<json|png|tif>-zone=<Z>.tsv.gz with "size<TAB>key" rows.
# tools/check_listing.py compares the result with the publisher's STAC.
set -eu
if [ "${1:-}" = "--zone" ]; then
  for k in json png tif; do
    env -u AWS_PROFILE aws s3 ls --no-sign-request --recursive \
      "s3://satellogic-earthview/data/$k/$2/" | awk '{print $3"\t"$4}' | gzip > "$3/$k-$2.tsv.gz"
  done
  exit 0
fi
out=$1
mkdir -p "$out"
env -u AWS_PROFILE aws s3 ls --no-sign-request s3://satellogic-earthview/data/json/ \
  | awk '{print $2}' | tr -d / > "$out/zones.txt"
# 12 zones in parallel keeps the request rate modest.
xargs -P 12 -I{} "$0" --zone {} "$out" < "$out/zones.txt"
