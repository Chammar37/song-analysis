.PHONY: setup setup-separation setup-listen analyze listen test test-listening smoke ui ui-start ui-open ui-stop ui-status

# Keep Make's recursive command-line values literal when exporting paths and search text.
override SONG := $(value SONG)
override LIBRARY := $(value LIBRARY)
override UI_FILE := $(value UI_FILE)
override SEARCH := $(value SEARCH)

export SONG START DURATION MODE MODEL DEVICE LIBRARY OPEN_UI
export VIEW SONG_ID ITEM UI_FILE CATEGORY SEARCH SECTION

setup:
	python3 scripts/setup.py

setup-separation:
	python3 scripts/setup.py separation

setup-listen:
	python3 scripts/setup.py listening

analyze:
	python3 scripts/run.py --make-analyze

listen:
	python3 scripts/run.py --make-listen

test:
	python3 scripts/run.py --test

test-listening:
	python3 scripts/run.py --test-listening

smoke:
	python3 scripts/test_install.py

ui ui-start:
	python3 scripts/library_ui.py start

ui-open:
	python3 scripts/library_ui.py start --open

ui-stop:
	python3 scripts/library_ui.py stop

ui-status:
	python3 scripts/library_ui.py status
