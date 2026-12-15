PY ?= python3
TRACKS ?= 24

.PHONY: deps tracks bench bench-quick aggregate report page test clean

deps:          ## install python deps locally (docker not required)
	pip install -r requirements.txt

tracks:        ## generate the test library
	PYTHONPATH=. $(PY) -c "from bench.run import make_tracks; make_tracks($(TRACKS))"

bench:         ## full suite, 3 runs per case, then the median table
	PYTHONPATH=. $(PY) bench/run.py --tracks $(TRACKS) --repeats 3
	PYTHONPATH=. $(PY) bench/aggregate.py

bench-quick:   ## one scenario, one run
	PYTHONPATH=. $(PY) bench/run.py --tracks 12 --cases 0

aggregate:     ## median + observed range across repeated runs
	PYTHONPATH=. $(PY) bench/aggregate.py

report:        ## per-run table, no aggregation
	PYTHONPATH=. $(PY) bench/report.py

page:          ## rebuild the replay data for the visualiser
	PYTHONPATH=. $(PY) bench/replay.py

test:          ## run the test suite
	PYTHONPATH=. $(PY) -m pytest tests/ -q

clean:
	rm -rf data/index.sqlite data/dagster_home bench/results/*.jsonl
