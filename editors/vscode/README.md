# LanguageExperiment for VS Code

Highlighting, bracket matching, comment toggling and two-space indentation for `.lge` files.
From the root of the repository:

    make vscode
    codium --install-extension build/lge.vsix    # or: code --install-extension ...

Names are coloured by convention, because a grammar can't look declarations up: `Node` is a
type, `NODE` is a constant, and a single capital letter counts as a constant except after `as`.
