PY ?= python3
TRACKS ?= 24

.PHONY: deps tracks bench bench-quick report page clean

deps:          ## install python deps locally (docker not required)
	pip install -r requirements.txt

tracks:        ## generate the test library
	PYTHONPATH=. $(PY) -c "from bench.run import make_tracks; make_tracks($(TRACKS))"

bench:         ## full suite: 6 scenarios x 3 transports
	PYTHONPATH=. $(PY) bench/run.py --tracks $(TRACKS)

bench-quick:   ## one scenario only
	PYTHONPATH=. $(PY) bench/run.py --tracks 12 --cases 0

report:        ## recompute the summary table from results.json
	PYTHONPATH=. $(PY) bench/report.py

page:          ## rebuild the replay data for the visualiser
	PYTHONPATH=. $(PY) bench/replay.py

clean:
	rm -rf data/index.sqlite bench/results/*.jsonl
