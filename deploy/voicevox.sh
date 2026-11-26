#!/usr/bin/env bash
# Run the VOICEVOX engine locally (CPU image; use the nvidia image if you have a GPU).
# Bound to localhost: only the Fluency Engine server talks to it.
exec docker run --rm --name voicevox -p 127.0.0.1:50021:50021 voicevox/voicevox_engine:cpu-latest
