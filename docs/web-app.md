# Web application

`theophrastus serve` also serves a web application at `http://127.0.0.1:8080`.

## Start a run

Say what should always be true and add the code. You can choose files, a folder or an archive, or drop them on the page. A public GitHub repository works too, if you add no files. Requirements and notes go into their own field as plain text, so that Theophrastus can quote them.

If you add no code, Theophrastus writes it from your description and then verifies it. The report says that the model wrote it.

## Follow it

The page follows the run while it goes on. The current step and the words of the model stay in view. Scroll up to stay where you are. You can also close the page and come back later.

## Read the answer

The answer comes first once the run is over. It says whether your property holds. A violation is shown with the values that cause it, the explanation of the model and a suggested fix. Each pass names the conditions under which it was checked.

Below it are any questions of the run and then everything that led to the answer. Open a property to see its assumptions, its specification, every attempt and the proposed correction.

`Report` and `Evidence` download the [results](reports.md).

## Chat

Chat is the same thing as a conversation. `Verify` starts a verification run that knows the results and answers before it, so every verdict in a reply still comes from an engine. `Ask` puts a question about the latest results to the model. Its answer is an opinion and not a verdict. Attach code to a message to add or replace it. A new chat offers example questions. Picking one attaches its code and specification.

The model can put questions to you. Your answers count from the next run, which the button below them starts.

If the server offers several [models](configuration.md#several-models), a picker next to the input chooses which one to ask.

Nothing is hidden. You can watch the thinking and the reply of the model while it writes them, together with the number of tokens so far. Every reply keeps the steps of the run, each prompt with the thinking and answer of the model and every attempt with its specification, command and log. Thinking shows if your model server returns it.

`Copy` puts the answers on your clipboard as Markdown. `Export` saves a file that adds every step, prompt, specification and log. Both can hold your code, so read them before you pass them on. A run's own page has the same buttons.

## Try an example

Examples loads code with a specification and an objective. `Check` runs the specification as it is and needs no model. `Chat` and `New run` take the code, specification and objective to a run of your own. The model reads the specification and writes its own.

## Find earlier runs

Projects keep all their runs. Search by name or objective, rename a project or delete it with its evidence.

## Check the setup

Setup shows whether the model and the engines are ready and which command builds the missing ones.
