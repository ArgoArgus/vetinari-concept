#!/usr/bin/env bash
# After the seed: Martin, the embeds, and the demo's pipeline, widgets and dashboards (playgroundctl demo-publish).
# This repository is the source of truth: files and dashboards that differ in the cluster are replaced from it.
exec playgroundctl demo-publish
