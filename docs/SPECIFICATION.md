# specification

## definitions

## functionality

## objectives

### 1 - improve basic flow handling

Status (2026-12-21): **partly built.** Built: the response is complete when a chunk
says `done`, and the responding model is checked against the requested one. Not
built: `think` and other request arguments from config; chat content in JSON.

- inspect message data to determine when current response is complete
- set additional arguments - e.g. think - from config
- change to submitting chat content in json format

checks
- confirm that model returned in response matches that specifed in the request
  * model='qwen2.5-coder:14b'

### 2 - minimum semantic information

Status (2026-12-21): **not built.**

    class ContextItemType(Enum):
      TEXT = 'TEXT' # includes text file
      IMAGE = 'IMAGE'

    @dataclass
    class ContextItem:
      type: ContextItemType
      description: str
      value: str

    class GrammaticalMood(Enum):
      Interrogative = 'question'
      Imperative = 'instruction'

    @dataclass
    class InvocationContext:
      items: list[ContextItem]

    @dataclass
    class Invocation:
      text: str
      mood: GrammaticalMood
      context: InvocationContext

### 3 - file based output

Status (2026-12-21): **built.** A task sends the files under `files/`, and the files
in the model's response are written to the run's `files/` folder.

- provide a set of input files (text)
- obtain a single output file

### 4 - allow user to cancel in the middle of a response/processing

Status (2026-12-21): **partly built.** Ctrl-C cancels the running command, a
streamed response included, and returns to the prompt (workplan W16). Not built:
anything richer, such as keeping or resuming a cancelled response.
