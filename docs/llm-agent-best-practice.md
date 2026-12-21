# Best practice for building an LLM agent

Summary as of December 2026. The principles hold for any provider. Items that
name a vendor feature (mostly Anthropic's Claude API) say so.

## 1. First decide whether you need an agent

Use an agent only when all four hold:

- **Complexity**: the task has many steps and can't be fully specified in advance.
- **Value**: the result is worth the extra cost and time.
- **Viability**: the model can actually do this kind of task.
- **Cost of error**: mistakes can be caught and undone (tests, review, rollback).

Otherwise use something simpler:

- **Single call**: classify, extract, summarise.
- **Workflow**: your code controls the steps, and the LLM fills in pieces.
- **Agent**: the model decides which tools to call, over many turns.

Most production failures come from building an agent where a workflow would
have done.

## 2. Keep the loop simple

The core loop is small: call the model, run the tools it asks for, send back
the results, and repeat until it stops. Ways to get one:

- **A loop you write yourself**: best when you need approval gates, custom
  logging or conditional execution.
- **An SDK tool runner**: you write only the tool functions.
- **A hosted agent platform** (e.g. Anthropic Managed Agents): it runs the loop
  and the sandbox, and stores agent configs with versions.
- **A full harness as a library** (e.g. Claude Agent SDK): it comes with file,
  shell and search tools, sub-agents and permissions.

Let the model plan. Recent models do worse with heavily scripted prompts that
spell out every step. Give the whole task up front instead: the goal, the
constraints, and what "done" looks like.

## 3. Design the tools carefully

Tools are the agent's interface, so they deserve as much care as an API.

- **Start broad, then split out risky actions.** A bash or code tool gives wide
  reach. Give an action its own typed tool when you need to:
  - gate it (sending, deleting or paying should need confirmation)
  - audit it
  - show it in your UI
  - run it in parallel (read-only tools are safe to parallelise)
  - enforce a rule (e.g. reject an edit if the file changed since it was last
    read)
- **Write clear names, descriptions and schemas.** Use strict schema validation
  so the arguments are always valid. Always parse tool input as JSON, never by
  matching strings.
- **Return errors as results** (an error flag on the tool result) instead of
  dropping them, so the model can recover.
- **Run parallel calls together.** Execute them concurrently and return all
  their results in one message.
- **Many tools:** use tool search or deferred loading so only the relevant
  definitions enter the context. Use skills so task-specific instructions load
  only when needed.
- **Many chained calls:** use programmatic tool calling. The model writes a
  script that calls the tools, and only the final output goes back into its
  context.
- **MCP** is the standard way to plug in external tool servers.

## 4. Manage the context deliberately

Context is the scarcest resource on long runs.

- **Context editing**: clear out old tool results and thinking blocks.
- **Compaction**: summarise earlier turns as you approach the limit.
- **Memory** (files or a store): keep state that must survive across sessions.
- **Sub-agents**: send reading-heavy or fan-out work (research, one task per
  file) to sub-agents, often on a cheaper model. They return a summary instead
  of filling the main context.
- **Change history only by appending.** Newer models check that earlier turns
  were not rewritten. To add an instruction mid-run, append a system message
  rather than editing the history.

## 5. Control cost and latency

- **Prompt caching:** put stable content first (tools, then the system prompt,
  then the conversation) and anything that varies last. Don't change the tools
  or the model mid-session. Check that cache reads are above zero.
- **Thinking and effort:** let the model decide how much to think, and tune
  effort per route, not globally. Use high effort for coding and long agentic
  tasks, low for sub-agents and chat.
- **Measure cost per completed task**, not per request. A cheaper call that
  needs retries isn't cheaper.
- **Budgets:** give the agent a task budget so it paces itself and finishes
  cleanly, plus hard limits (turns, money, wall-clock time) as guards against
  runaway loops.
- **Streaming:** stream long outputs, and set the output token limit high
  enough that answers aren't cut off.

## 6. Build in safety and control

- **Run tools in a sandbox** with limited network access and only the
  permissions they need.
- **Keep credentials outside the model's reach.** Use a vault or substitution
  when requests leave the sandbox, so the model never sees the real secrets.
- **Require a human for irreversible actions.** Use allow, ask or auto-evaluate
  policies per tool.
- **Treat tool results as untrusted data** (web pages, files, emails). This is
  the main defence against prompt injection. Put operator instructions only in
  the system channel.
- **Check every stop reason** (refusal, output limit reached, paused turn)
  before acting on the output. Set up fallbacks for refusals.

## 7. Evaluate and observe

- **Build an eval set early** from real tasks and transcripts, graded by code
  checks or an LLM judge against a rubric.
- **Tune against it** with separate training and held-out test sets. Don't
  accept any change as an improvement until it is measured.
- **Trace every run** (OpenTelemetry, or your platform's session viewer) and
  read the transcripts. Most bugs are visible there.
- **For tasks that produce one deliverable** ("keep going until it's right"),
  have a separate grader check the output against a rubric and send it back
  for another pass until it passes.

## 8. Migrate with care

Model upgrades change behaviour: effort defaults, whether thinking can be
turned off, forced tool choice, verbosity. Prompts written for older models are
often too prescriptive. When you upgrade, review the prompts and the harness
code, not just the model ID.

## In short

Use the simplest tier that works, a simple loop, well-designed and gated tools,
managed context, caching and effort tuning, a sandbox, and evals with tracing
from the start.
