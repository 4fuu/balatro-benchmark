# How to run a benchmark with your own pi configuration

pi owns its model configuration, so the benchmark does not define a format of
its own. Write a pi agent directory and pass it in:

```sh
export BENCH_MODEL_A_KEY=sk-...
balatro-bench run --client pi \
  --client-config pi-config.example \
  --seed BENCHMRK --wiki-dir data/wiki
```

The directory is handed to pi untouched, so anything pi supports works here:
any provider, any endpoint, any API shape, any number of models. The benchmark
never reads or rewrites it.

## The directory

One file, `models.json`. Copy [`pi-config.example/models.json`](pi-config.example/models.json)
and fill in your endpoints. It follows pi's own schema, documented at
<https://pi.dev/docs/latest/models-configuration>.

The key is not written in the file. `"apiKey": "$BENCH_MODEL_A_KEY"` names an
environment variable, and pi reads the value when the run starts.

## Choosing a model

pi picks the model its configuration offers. To select one explicitly, add it
to the command through pi's own flags in the adapter's environment, or keep one
model per directory and pass the directory you want.

## Other clients

A different client brings its own configuration in its own format. Pass it with
the same `--client-config` flag; the adapter decides what the path means.
