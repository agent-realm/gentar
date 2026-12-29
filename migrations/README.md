# Scenario format migrations

`FORMAT` holds the number of the scenario format this gentar reads. An adopter's number is
`format` in its `gentar/engine.toml`; without that file it is 1. When the two differ, a run is
refused with the way out.

**Raise the number** when a suite, a `policy.toml` or a `hooks.py` that the last release accepted
would now be refused or read differently. A new optional key does not raise it.

**Raising it to N needs, in the same pull request:**

1. `to_N.py` here, with one function:

       def migrate(root):      # pathlib.Path of the adopter's checkout
           ...                 # edit files under root/gentar in place
           return []           # what a person must decide, one string each

   Edit text, do not rewrite files from parsed data: comments and layout stay. It must be safe to
   run twice, and may only edit files that exist, under `gentar/`, and are not the kit's.

   If the files say something else afterwards (a key renamed, a value moved), declare it with a
   second function, which makes the same change to the parsed data:

       def expected(name, doc):    # "gentar/scenarios/x.toml", its parsed content before
           ...                     # change doc
           return doc

   The update compares this with what the edited text parses to, in the files `migrate` left alone
   too. A difference is refused, so the two have to agree, and a file already in the new form must
   come back unchanged; without `expected`, nothing a file says may change.
2. A frozen set of suites in the new format, `coordinator/tests/corpus/format-N/`. The older sets
   are never edited: they are what the migrations are tested on.
3. An "Upgrade, for adopters" section in the release note.

`bin/update-subject` runs the migrations. It refuses one that breaks a rule above, and puts
every declared change in its output and in the commit message, for the adopter to read. `coordinator/tests/test_formats.py` holds
this directory to the rules above.
