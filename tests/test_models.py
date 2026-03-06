"""数据模型测试。"""

from marsagent.models.agent_models import AgentCapability, AgentResult, AgentStatus
from marsagent.models.task_models import AgentTask, TaskPlan, TaskStep


class TestAgentModels:
    def test_agent_capability(self):
        cap = AgentCapability(
            name="test",
            description="test capability",
            keywords=["a", "b"],
        )
        assert cap.name == "test"
        assert cap.priority == 0

    def test_agent_result_success(self):
        result = AgentResult(success=True, data={"key": "value"}, summary="done")
        assert result.success is True
        assert result.error is None

    def test_agent_result_failure(self):
        result = AgentResult(success=False, error="something went wrong")
        assert result.success is False

    def test_agent_task_default_id(self):
        task = AgentTask(instruction="test")
        assert task.task_id.startswith("task_")
        assert len(task.task_id) > 5

    def test_task_plan(self):
        plan = TaskPlan(
            user_message="test query",
            intent="db_query",
            steps=[
                TaskStep(step_id=1, agent_name="db_agent", instruction="select *"),
                TaskStep(step_id=2, agent_name="sandbox_agent", instruction="analyze", depends_on=[1]),
            ],
            parallel_groups=[[1], [2]],
        )
        assert len(plan.steps) == 2
        assert plan.steps[1].depends_on == [1]


class TestHelpers:
    def test_dangerous_sql_detection(self):
        from marsagent.utils.helpers import is_dangerous_sql

        assert is_dangerous_sql("DROP TABLE users") is True
        assert is_dangerous_sql("DELETE FROM orders") is True
        assert is_dangerous_sql("SELECT * FROM users") is False
        assert is_dangerous_sql("select count(*) from orders") is False

    def test_mask_phone(self):
        from marsagent.utils.helpers import mask_phone

        assert mask_phone("13812345678") == "138****5678"

    def test_generate_task_id(self):
        from marsagent.utils.helpers import generate_task_id

        tid = generate_task_id()
        assert tid.startswith("task_")
