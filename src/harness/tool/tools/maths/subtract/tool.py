from model.model import Tool, ToolTag


async def subtract(minuend: float, subtrahend: float) -> str:
    """
    return the difference between two real numbers (floats)

    Args:
        minuend: the number to subtract from
        subtrahend: the number to subtract

    Returns:
        The difference, as a string
    """

    return str(minuend - subtrahend)


def new_tool() -> Tool:
    return Tool(subtract, [ToolTag.MATHEMATICS, ToolTag.ARITHMETIC])
