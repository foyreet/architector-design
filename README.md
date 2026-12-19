# Architector Design

[![Support this project on Boosty](https://img.shields.io/badge/Support_this_project-Boosty-FA5B28?style=flat&logo=githubsponsors&logoColor=EA4AAA)](https://boosty.to/foyreet/donate)

Architector Design is a local workspace for turning a problem into a design document. Name a task, explore the problem, compare possible solutions, define metrics, and assemble the document. Open any of the four stages directly from the task list. AI settings and editable guidelines are stored on your computer.

AI features use your current input and saved material from the other stages of the same task. You can start at any stage. When generating solution cases or a draft, you can describe the task directly in the prompt. Suggestions are applied only after you select them.

Choose **English** or **Русский** in the top bar. The browser remembers your choice. The interface, in-app guidance, PDF headings, and new AI suggestions use the selected language. You can customize and reset the guidelines independently for each language. Task content and verbatim source quotes stay in their original language.

## Getting started

You need Python 3.11 or later. No additional dependencies are required to run the app.

```sh
git clone https://github.com/foyreet/architector-design.git
cd architector-design
python3 run_local.py
```

On Windows, run `py run_local.py`. The app opens the [workspace home](http://127.0.0.1:8771/) in your browser. Choose **Mock Interview** to practice or **Design Studio** to open your tasks. Use `--port` to change the port or `--no-browser` to skip opening the browser.

Open **AI settings** on the home page, in Mock Interview or in Design Studio. Both tools use the same connection.

- **ChatGPT account via Codex**. Install the Codex CLI if needed, click **Sign in with ChatGPT**, then open the sign-in link and enter the displayed code on the OpenAI page. Return and click **Check again** to confirm. Access depends on your account.
- **Compatible API**. Enter the endpoint, model and API key if required. Switching to Codex keeps the saved API settings locally. The key is reused only for the same endpoint.

You can edit documents manually without connecting a model.

For detailed examples, see the [user guide (in Russian)](GUIDE.md).

## ML system design interviews

Open **Mock Interview** on the home page. Choose a built-in case or select a folder with your own Markdown notes. Give each note a title and a `## Question` section. Choose two or three follow-up questions per stage. Work through five stages, then review the feedback and ask follow-up questions about your results.

Configure AI in **AI settings** before starting. The model receives your answers and, for a local case, its notes and up to four photos. Use a provider that supports image input for photo cases. Interview history lives in `data/workspace/interviews/sessions.sqlite3` by default.

### Optional microphone setup

In Mock Interview, click **Microphone → Install**. You can keep typing during installation. When setup finishes, click **Microphone** again and allow browser access to start recording. Stop to transcribe locally, then review the draft before sending it. Canceling setup leaves text answers available.

Setup downloads a multilingual Whisper model (~60 MB) from Hugging Face using curl and verifies its SHA-256. If no `whisper-cli` is available, it also installs pywhispercpp and its dependencies from PyPI in an isolated environment. Files stay under `workspace/interviews/speech` in the server data directory. This requires internet for setup, Python 3.11+ with venv and pip, and compatible binary wheels. If wheels are unavailable, install [whisper.cpp](https://github.com/ggml-org/whisper.cpp) and put `whisper-cli` on PATH.

Alternatively, run `python3 setup_voice.py` from the project root with the server’s `ARCHITECT_DESIGN_DATA_DIR` setting and reload the page. On macOS the command-line installer prefers Homebrew when available.

To use your own installation, set `ARCHITECT_INTERVIEW_WHISPER_BIN` and `ARCHITECT_INTERVIEW_WHISPER_MODEL` to the whisper.cpp executable and model paths.

### Solution architecture

Open **Solution architecture** during an interview. Choose **Code** to paste or edit Mermaid and see a live preview, or use **Generate with AI** to draw from the interview and your draft. The preview runs locally using the bundled Mermaid library. Only AI generation sends the diagram and interview context to your configured model. Edits are saved per interview in the current browser.

Zoom with **+** and **−**, drag the enlarged diagram, or use **Fit** and **Full screen**. Download the entire diagram as PNG or SVG, or keep the editable source as Markdown (MD). If rendering fails, the source remains editable and downloadable. Describe design decisions in your answers as the diagram is not included in interview scoring.

### Interview MCP

Practice in Claude Code or Codex with the agent as your interviewer. It prepares the case, asks follow-up questions and scores the interview, so you don't need to configure a model in **AI settings**. The server works independently of the task MCP server and can run while the web app is closed. From the repository root, create a virtual environment if needed and install the MCP dependencies.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-mcp.txt
```

Register it with your preferred client.

```sh
# Codex
codex mcp add ml-interview -- "$PWD/.venv/bin/python" "$PWD/interview_mcp.py"
# Claude Code
claude mcp add --transport stdio ml-interview -- "$PWD/.venv/bin/python" "$PWD/interview_mcp.py"
```

Start a new chat and ask “List the interview cases and wait for my choice” or “Resume my last unfinished interview.” Use the same data directory as the web app and refresh the page to see answers saved by the agent. You can continue the interview in the browser, where the model from **AI settings** takes over as the interviewer.

For a local case, the agent's model receives its notes and up to four photos. The agent is told to keep the reference solution private, but you can see it if you expand the tool results in the chat.

## Agent plugin

Review an existing ML design document in Codex or Claude Code. The plugin works with pasted text or a document you share with the agent. It checks the problem and metrics, data and labels, design alternatives, validation and launch criteria. Findings include evidence from the document and a question or change that would resolve the issue. The agent replies in your language. This workflow runs entirely in the agent using the document you share.

### Codex

From this repository, install the plugin from the local marketplace and start a new Codex session.

```sh
codex plugin marketplace add "$PWD"
codex plugin add architector-review@architector-plugins
```

In the Codex desktop app, open **Plugins**, select the **Architector Design** marketplace, and install **Architector Design**.

### Claude Code

From this repository, start Claude Code with the plugin loaded for the session.

```sh
claude --plugin-dir ./plugins/architector-review
```

For a persistent installation, run `claude plugin marketplace add .` and then `claude plugin install architector-review@architector-plugins`.

### Review a document

Share your document and ask “Review this ML design doc with Architector. Focus on mismatches between the primary metric and the experiment plan.” In Claude Code, you can invoke `/architector-review:review-design-doc` explicitly.

## FigJam to ML design draft

The `figjam-to-design-doc` skill reads a FigJam sketch through the official Figma MCP and turns it into a Markdown ML design draft. It records the board nodes and the definitions each section uses. The same skill can create a FigJam sketch when requested. Review the resulting document with `review-design-doc`.

Connect Figma using its [official setup guide for Codex and Claude Code](https://developers.figma.com/docs/figma-mcp-server/remote-server-installation/). The remote server is `https://mcp.figma.com/mcp`. Figma prompts you to sign in and authorize the connection. For native canvas editing, install the official Figma plugin for your client, which includes the FigJam skills. If you already connected Figma, the Architector plugin uses that connection.

Try the [subscription ranking sketch](examples/figjam-subscription-ranking.md). Give the Mermaid diagram to your agent and ask it to create a FigJam draft. Then ask it to use `figjam-to-design-doc` on the resulting link. The sketch is a fictional example with open questions and no measured results.

## Local MCP

Use the optional MCP server to work with the same tasks as the browser. It supports problem trees, solution cases, metric hierarchies, design documents, Excalidraw boards and editable Russian and English methodologies. Agents can read and edit saved content. The built-in AI tools return proposals for questions, cases, metrics, drafts and reviews, and can research similar solutions.

### Install and start

Run these commands from the project directory and keep the app running while you use MCP.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-mcp.txt
python3 run_local.py --no-browser
```

On Windows, use `py` in place of `python3` and `.venv\Scripts\python.exe` in place of `.venv/bin/python`.

### Connect Claude Code or Codex

In a second terminal in the same project directory, run the command for your client.

```sh
claude mcp add --transport stdio architector -- \
  "$PWD/.venv/bin/python" "$PWD/mcp_server.py"

codex mcp add architector -- \
  "$PWD/.venv/bin/python" "$PWD/mcp_server.py"
```

Use `claude mcp list` or `codex mcp get architector` to check registration, then start a new session. If the app runs on a different port, append `--port PORT` after `mcp_server.py` and use the same port number.

### Connect Claude Desktop

Open the local MCP configuration and add `architector` under `mcpServers`. Replace the example paths with the absolute paths on your machine, then restart Claude Desktop. [Claude Desktop configuration guide](https://modelcontextprotocol.io/docs/develop/connect-local-servers)

```json
{
  "mcpServers": {
    "architector": {
      "command": "/path/to/architector-design/.venv/bin/python",
      "args": ["/path/to/architector-design/mcp_server.py"]
    }
  }
}
```

### Verify with a task

Ask the agent “List my tasks in Architector.” Once that works, try “Open the subscription ranking task and compare the metrics section with the metric tree.” The agent uses `list_tasks` to find tasks and `get_task` to read saved stages.

When saving a section through MCP, use `section_sources` to cite answer IDs, case positions and metric IDs from `get_task`. Pass the corresponding revisions in `source_versions`. Architector saves the structured snapshots and preserves references in sections omitted from the update.

The MCP connection uses stdio, and the app stays on loopback. Your agent may send tool results to its model provider, and built-in AI tools use the provider configured in the app. Manage provider credentials and sign-in in **AI settings**.

## Export agent skills

Export Architector's methodologies as six [Agent Skills](https://agentskills.io/specification) for problem discovery, solution cases, solution research, metrics, drafting and review.

```sh
python3 export_skills.py --language en
python3 export_skills.py --language ru --saved --output my-architector-skills.zip
```

The first command exports the built-in English methodologies. Use `--saved` to export your current methodologies in the selected language. If your running app uses a custom `ARCHITECT_DESIGN_DATA_DIR`, set the same value for the export. The archive contains skill instructions and methodology text and reads only the methodology settings for a saved export.

Extract the skill folders directly into your project's `.claude/skills/` for [Claude Code](https://code.claude.com/docs/en/skills) or `.agents/skills/` for [Codex](https://learn.chatgpt.com/docs/build-skills). Choose the Russian or English export before extracting because the folders use the same skill names in both languages.

Try asking the agent to use `architector-review-design-doc` to check the metrics section of a design document. The skill can work from a document you provide. With [Local MCP](#local-mcp) connected, it can also compare the saved document with the task's current sources.

## Migrating existing tasks

Before creating your first task, run this command from your new checkout. Replace the example path with the location of your original Architector database.

```sh
python3 migrate_design.py "/path/to/architector/data/workspace/local/documents.sqlite3"
```

The script copies saved documents, trees, cases, links, and guidelines into an empty data store. It opens the original database in read-only mode. Save any unsaved browser drafts in the original app before migrating, and configure your AI connection separately in the new app.

To back up your data, stop the app and copy its `data/` directory. Set the `ARCHITECT_DESIGN_DATA_DIR` environment variable to use a different data directory.

## Problem space

Open **Tasks** and select **Problems** for the task you want to work on. Click the root to write the problem statement, then add a top-level question with **+ Question** or use **Suggest questions with AI**. Each question can have an answer and up to two levels of follow-up questions.

Click **Save** to save the tree. Use the task list to open another task or create a new one. Trees linked to previously saved design documents appear automatically.

## Solution space

After recording answers in the problem tree, open **Solutions**. To add your own case, click **+ Case**, enter a title, and click **Save cases**. You can fill in the other fields later. Saved cases are available when you build a draft.

**Suggest cases with AI** sends the task and completed answers to the connected model. For each subtask, the model suggests acceptance criteria, an approach, and a rationale grounded in the answers. Select the suggestions you want and click **Add selected cases**. The app appends them after existing cases. Click **Save cases** to save the list.

Each case has two editable search queries, one for the business problem and one for the technical requirements. **Find similar solutions online** searches the web for past implementations and failures, arXiv and Crossref for papers, and GitHub for implementations. The model evaluates the titles, abstracts, and search snippets it finds. It explains the business and technical similarities separately and suggests what to verify before adopting an approach. When a source has a known outcome, the app shows an excerpt. Click **Save cases** to keep the results.

## Metric hierarchy

Open **Metrics** from the task list. Click the root to enter the business goal. Add metrics and child metrics, and specify their formulas, units, data sources, and measurement windows. Each metric card lets you describe how the metric relates to its parent and how to verify that relationship. Use **Suggest metrics with AI** to preview suggestions and add them under the goal or a selected metric.

## Drafting and reviewing design documents

In the **Dataset** section, click **Insert outline** to add four subsections: ETL, filtering, feature engineering, and labeling. Under feature engineering, describe what the model receives at prediction time.

If older tasks share a tree, use **Separate shared trees** from the task's menu to create copies of the shared trees and their cases for that task. When document versions conflict, saving the document as a separate copy also creates independent copies of its materials. Sources that are no longer linked to the task remain readable in the document section.

In the editor, click **Build draft** and select the cases to include. The app uses the current task's problem tree and metric hierarchy automatically. In the **Metrics** section, the model connects the success metric to the business goal and explains how to measure it and validate proxy metrics. Expand **Section sources** to see the version and definitions of the metrics used.

Review the proposed text and its sources. Empty sections are selected by default. Select any existing sections whose text you want to replace. Click **Apply selected sections**, then **Save**. If linked sources change, the editor flags sections that may need another look.

Click **Download PDF** to save the current document with its formatted sections and sources.

**Review document** sends the current text, including unsaved edits, and the original metric definitions from accepted sections to the connected model. Each review question includes a quote from the relevant section and an explanation of why the question matters.

For diagrams and experiment runs, see [Architector](https://github.com/foyreet/architector).

## Support the project

If Architector Design helps you plan ML systems, you can [support development on Boosty](https://boosty.to/foyreet/posts/f1de6276-b50c-47ee-bcf5-a60d94ef9fa0). Donations are optional.
