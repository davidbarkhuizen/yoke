from harness.command.abstract import AbstractHarnessCommand, split_args
from harness.task.task_logic import execute_task
from model.model import RawPromptResponse


class TaskCommand(AbstractHarnessCommand):
    @property
    def command(self) -> str:
        return "!"

    @property
    def usage(self) -> str:
        return f"{self.command} [task-name] [user-specification]"

    async def execute(self, model: str, args_text: str) -> bool:

        args: list[str] = split_args(args_text)
        if len(args) == 0:
            return self.usage_error("no task named")

        if len(args) == 1:
            return self.usage_error("no user specification for the task")

        task: str = args[0]
        user_specification_name: str = args[1]

        rsp: RawPromptResponse | None = await execute_task(
            config=self.config,
            client=self.client,
            console=self.console,
            model=model,
            task=task,
            user_specification_name=user_specification_name,
        )
        return not rsp.failed if rsp is not None else False
