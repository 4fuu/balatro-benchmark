# How to run a benchmark with your own pi configuration

pi owns its model configuration, so the benchmark does not define a format of
its own. Write a pi agent directory and pass it in:

```sh
export BENCH_MODEL_A_KEY=sk-...
balatro-bench run --client pi \
  --client-config pi-config.example \
  --seed BENCHMRK --wiki-dir data/wiki
```

The directory is copied into a private agent directory for the run. Your
`models.json` is never read or rewritten, so anything pi supports works here:
any provider, any endpoint, any API shape, any number of models. The adapter
only merges the `balatro-bench` entry into `mcp.json`, because wiring pi to the
game server is the adapter's job; any other MCP servers you configured are
kept. Your directory itself is never written to.

In containers the same directory is mounted read-only:

```sh
CLIENT_CONFIG=./pi-config.example ./run-bench.sh --seed ALPHA
```

## The directory

One file, `models.json`. Copy [`pi-config.example/models.json`](pi-config.example/models.json)
and fill in your endpoints. It follows pi's own schema, documented at
<https://pi.dev/docs/latest/models-configuration>.

The key is not written in the file. `"apiKey": "$BENCH_MODEL_A_KEY"` names an
environment variable, and pi reads the value when the run starts.

## Choosing a model

pi picks the model its configuration offers. To select one explicitly, set
`BALATRO_BENCH_PI_PROVIDER` and `BALATRO_BENCH_PI_MODEL` in the environment, or
keep one model per directory and pass the directory you want.

## Other clients

A different client brings its own configuration in its own format. Pass it with
the same `--client-config` flag; the adapter decides what the path means.
