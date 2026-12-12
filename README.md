# Architector Design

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

On Windows, run `py run_local.py`. The app opens the [task list](http://127.0.0.1:8771/) in your browser. Use `--port` to change the port or `--no-browser` to skip opening the browser.

From the task list, open **AI settings** to configure a compatible API or sign in with Codex. You can edit everything manually without connecting a model.

For detailed examples, see the [user guide (in Russian)](GUIDE.md).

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
