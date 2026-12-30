import pytest

from app.domain.schemas.asset_thesis import AssetThesisRequest
from app.llm.tracing import llm_stage, record_llm_call
from app.workflows.asset_thesis.runner import AssetThesisGraphRunner


async def test_runner_opens_one_trace_per_run(tmp_path):
    seen = []

    class Graph:
        async def ainvoke(self, state):
            with llm_stage("overview"):
                await record_llm_call(
                    model="m", prompt="p", seconds=0, reasoning="r", output="o"
                )
            seen.append(state)
            return {}

    runner = AssetThesisGraphRunner(thesis_graph=Graph(), trace_dir=tmp_path)  # type: ignore[arg-type]
    with pytest.raises(Exception, match="generation failed"):
        await runner.run(AssetThesisRequest(asset="MA", asset_type="stock"))

    (trace,) = tmp_path.glob("thesis_MA_*.txt")
    assert "stage: overview" in trace.read_text()
