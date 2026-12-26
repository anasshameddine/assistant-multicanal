import mlflow

print("mlflow", mlflow.__version__)
mlflow.set_tracking_uri("http://127.0.0.1:5000")
runs = mlflow.search_runs(experiment_names=["triage"], output_format="list")
print(len(runs), "essai(s)")
for r in runs:
    m = r.data.metrics
    print(r.info.run_name, "exactitude", round(m.get("accuracy", 0), 2), "F1 macro", round(m.get("f1_macro", 0), 2))
