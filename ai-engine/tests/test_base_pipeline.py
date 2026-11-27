"""Pipeline framework: ordering, early stop, error isolation, usage accounting."""

from decimal import Decimal

from src.pipelines.base import Pipeline, PipelineContext, Stage, UsageAccumulator


def _ctx():
    return PipelineContext(correlation_id="c1", user_id="u1", thread_id="t1")


class Recorder(Stage):
    def __init__(self, label, log, stop=False, boom=None):
        self.label, self.log, self.stop, self.boom = label, log, stop, boom

    @property
    def name(self):
        return self.label

    async def process(self, ctx):
        self.log.append(self.label)
        if self.boom:
            raise self.boom
        ctx.data[self.label] = True
        ctx.should_stop = self.stop
        return ctx


async def test_stages_run_in_order_and_share_context():
    log = []
    ctx = await Pipeline("p", [Recorder("a", log), Recorder("b", log), Recorder("c", log)]).execute(_ctx())
    assert log == ["a", "b", "c"]
    assert ctx.data == {"a": True, "b": True, "c": True}
    assert ctx.errors == []


async def test_should_stop_skips_remaining_stages_without_error():
    log = []
    ctx = await Pipeline("p", [Recorder("a", log), Recorder("b", log, stop=True), Recorder("c", log)]).execute(_ctx())
    assert log == ["a", "b"]
    assert ctx.errors == []
    assert "c" not in ctx.data


async def test_stage_exception_is_isolated_recorded_and_halts_pipeline():
    log = []
    stages = [Recorder("a", log), Recorder("bad", log, boom=ValueError("kaput")), Recorder("c", log)]
    ctx = await Pipeline("p", stages).execute(_ctx())  # must not raise
    assert log == ["a", "bad"]
    assert ctx.errors == ["bad: kaput"]
    assert ctx.should_stop is True
    assert ctx.data == {"a": True}  # work done before the failure is preserved


async def test_empty_pipeline_returns_context_untouched():
    ctx = _ctx()
    assert await Pipeline("empty", []).execute(ctx) is ctx


def test_default_stage_name_is_class_name():
    class MyStage(Stage):
        async def process(self, ctx):
            return ctx

    assert MyStage().name == "MyStage"


def test_usage_accumulator_sums_and_coerces_decimal_cost():
    u = UsageAccumulator()
    u.add(100, 20, Decimal("0.0012"))
    u.add(50, 5, 0.0003)
    d = u.to_dict()
    assert d["input_tokens"] == 150 and d["output_tokens"] == 25 and d["llm_calls"] == 2
    assert isinstance(d["total_cost"], float)
    assert abs(d["total_cost"] - 0.0015) < 1e-12


def test_contexts_do_not_share_mutable_defaults():
    a, b = _ctx(), _ctx()
    a.data["x"] = 1
    a.errors.append("e")
    a.usage.add(1, 1, 0.0)
    assert b.data == {} and b.errors == [] and b.usage.llm_calls == 0
