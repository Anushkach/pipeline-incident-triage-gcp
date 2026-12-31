"""Compile the Vertex AI pipeline: validate -> train -> evaluate -> gate -> register or reject."""
import argparse
from pathlib import Path

from kfp import compiler, dsl

PACKAGE = "incident_triage.ml"


def build(image):
    def step(module, args):
        return dsl.ContainerSpec(image=image, command=["python", "-m", f"{PACKAGE}.{module}"], args=args)

    @dsl.container_component
    def validate_data(dataset: dsl.Output[dsl.Dataset]):
        return step("dataset", ["--output", dataset.path])

    @dsl.container_component
    def train_model(dataset: dsl.Input[dsl.Dataset], release: str, label_noise: str, model: dsl.Output[dsl.Model]):
        return step("train", ["--data", dataset.path, "--model-dir", model.path,
                              "--release", release, "--label-noise", label_noise])

    @dsl.container_component
    def evaluate_model(dataset: dsl.Input[dsl.Dataset], model: dsl.Input[dsl.Model],
                       report: dsl.Output[dsl.Artifact], decision: dsl.OutputPath(str)):
        return step("evaluate", ["--data", dataset.path, "--model-dir", model.path,
                                 "--report", report.path, "--decision", decision])

    @dsl.container_component
    def register_candidate(project: str, region: str, release: str,
                           model: dsl.Input[dsl.Model], report: dsl.Input[dsl.Artifact]):
        return step("register", ["--project", project, "--region", region, "--release", release,
                                 "--artifact-uri", model.uri, "--image", image, "--report", report.path])

    @dsl.container_component
    def reject_candidate(report: dsl.Input[dsl.Artifact]):
        return step("reject", [report.path])

    def small(task):
        return task.set_cpu_limit("2").set_memory_limit("4G").set_caching_options(False)

    @dsl.pipeline(name="incident-classifier-training")
    def pipeline(project: str, region: str, release: str, fault_injection_label_noise: str = "0"):
        data = small(validate_data())
        trained = small(train_model(dataset=data.outputs["dataset"], release=release,
                                    label_noise=fault_injection_label_noise))
        scored = small(evaluate_model(dataset=data.outputs["dataset"], model=trained.outputs["model"]))
        with dsl.If(scored.outputs["decision"] == "pass", name="gate-passed"):
            small(register_candidate(project=project, region=region, release=release,
                                     model=trained.outputs["model"], report=scored.outputs["report"]))
        with dsl.Else(name="gate-failed"):
            small(reject_candidate(report=scored.outputs["report"]))

    return pipeline


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--output", default="build/pipeline.json")
    args = parser.parse_args()
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    compiler.Compiler().compile(build(args.image), args.output)
    print(f"Compiled {args.output}")
