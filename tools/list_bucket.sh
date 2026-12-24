#!/usr/bin/env bash
# List the publisher's bucket, one UTM zone at a time, anonymously.
#   tools/list_bucket.sh <listing_dir>
# Writes <listing_dir>/<json|png|tif>-zone=<Z>.tsv.gz with "size<TAB>key" rows.
# tools/check_listing.py compares the result with the publisher's STAC.
#
# A run lists into a fresh temporary directory and replaces <listing_dir>
# only when every listing succeeded, so a failed run never leaves a partial
# or stale listing behind.
set -euo pipefail
if [ "${1:-}" = "--zone" ]; then
  for k in json png tif; do
    env -u AWS_PROFILE aws s3 ls --no-sign-request --recursive \
      "s3://satellogic-earthview/data/$k/$2/" | awk '{print $3"\t"$4}' | gzip > "$3/$k-$2.tsv.gz"
  done
  exit 0
fi
out=${1%/}
# Only a directory this script made may be replaced: it holds the marker.
if [ -e "$out" ] && [ ! -e "$out/.earthview-listing" ]; then
  echo "$out exists and is not a listing from this script; refusing to replace it" >&2
  exit 1
fi
tmp=$(mktemp -d "$out.tmp.XXXXXX")
touch "$tmp/.earthview-listing"
env -u AWS_PROFILE aws s3 ls --no-sign-request s3://satellogic-earthview/data/json/ \
  | awk '{print $2}' | tr -d / > "$tmp/zones.txt"
[ -s "$tmp/zones.txt" ] || { echo "no zones listed" >&2; exit 1; }
# 12 zones in parallel keeps the request rate modest. xargs exits non-zero
# if any zone fails.
xargs -P 12 -I{} "$0" --zone {} "$tmp" < "$tmp/zones.txt"
# Keep the previous listing until the new one is in place.
# The backup path is new and unique to this run, so nothing else is moved
# into it or deleted with it. A failed install puts the old listing back.
# Check ownership again at the swap: the directory may have appeared while
# the listing ran. This script is not meant to run twice at once.
if [ -e "$out" ] && [ ! -e "$out/.earthview-listing" ]; then
  echo "$out appeared during the listing and is not ours; the new listing is in $tmp" >&2
  exit 1
fi
if [ -e "$out" ]; then
  old=$(mktemp -d "$out.old.XXXXXX")
  mv "$out" "$old/listing"
  if mv "$tmp" "$out"; then
    rm -rf "$old"
  else
    mv "$old/listing" "$out" && rmdir "$old"
    exit 1
  fi
else
  mv "$tmp" "$out"
fi
