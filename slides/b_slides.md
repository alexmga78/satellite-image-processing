# Slides 4, 5 and 11 (B · Alex)

The texts, layout and speaker notes of Alex's three slides: Architecture, Infrastructure, and Lessons and conclusions. The slide list, speakers and timings are in `docs/PLAN.md`, section 12.

## How to use it

1. Build the three slides in the team's deck in Google Slides.
2. Put the text under "On the slide" on the slide as written, and the text under "Speaker notes" into the speaker notes of the slide.
3. The text in square brackets on slides 5 and 11 waits for the benchmarks and for `docs/COSTS.md`. Colour it orange so that it is easy to find, and replace it before the rehearsal, also in the speaker notes of slide 11.
4. Every number on the slides must be one of the numbers in this file. The table at the end says where each one comes from.

## Format of all three slides

- 16:9. If the deck has a theme, the slides use it unchanged. If it has none: white background, text in dark grey (#1F1F1C), one accent colour, blue (#2F7BD9), used sparingly, and one sans-serif font throughout.
- Slide title 30 to 36 pt, other text at least 18 pt, text inside a diagram at least 14 pt. Text is never shrunk to make it fit.
- No stock photos, clip art, decorative icons, emoji, drop shadows, gradients or animations. Empty space stays empty.
- The slide number is in the footer, at the bottom right.
- English, in plain words, with "vCPUs", "NDVI", "JupyterLab" and "PySpark" written exactly like that.

## Slide 4 of 11: Architecture

Alex speaks for 1 minute 15 seconds.

**Purpose.** The audience should leave this slide knowing one thing: we copy the satellite data once into our own storage, and every measurement reads from there.

**Layout.** The title at the top. Below it one diagram that takes the full width and most of the height. Under the diagram one single line of text, centred.

**On the slide**

- Title: Architecture: stage the data once, benchmark from our own bucket
- Line under the diagram: Every benchmark reads our bucket, never Copernicus: we measure Spark, not the archive.

**Diagram.** `report/figures/architecture.png`, placed as it is: not redrawn, cropped or recoloured, and with nothing on top of it.

**Speaker notes**

> Our pipeline has four stages. First we search the open Copernicus catalogue for Sentinel-2 scenes over four tiles around Bucharest, and we write the selection into manifests of 1, 4, 16 and 64 scenes. Second, and only once, we copy three layers of every scene into our own bucket: red, near-infrared and the cloud classification. That is 64 scenes and 16 gigabytes, in the same region as the cluster. Third, a PySpark job on the cluster cuts every scene into windows, masks the clouds and computes NDVI for each window in parallel. Fourth, notebooks in JupyterLab turn the results into time series, maps and the speedup plots you will see later. The design decision is the blue box. Every benchmark reads from our bucket and never from Copernicus, so what we measure is Spark and our cluster, not the speed or the availability of somebody else's archive. The harness at the bottom repeats every run and keeps one record per run. All our numbers come from those records.

## Slide 5 of 11: Infrastructure

Alex speaks for 1 minute.

**Purpose.** The audience should see that the cluster is small, that we vary "nodes" in a controlled way, and that it costs very little.

**Layout.** The title at the top. Below it three columns of equal width, side by side. Each column has a short heading in the accent colour and exactly three lines of text under it. No boxes around the columns; a thin grey vertical line between them is fine. Nothing else on the slide.

**On the slide**

- Title: Infrastructure: cluster, scaling, cost
- Column 1, heading "Cluster":
  - 1 master + 3 workers, e2-standard-2
  - 8 of the 12 vCPUs our project may run
  - Up in about 6 minutes, down in about 1
- Column 2, heading "Scaling":
  - Nodes = active executors: 1, 2 or 3
  - One 2-core executor fills one worker
  - Executor memory sized from the live cluster
- Column 3, heading "Cost":
  - About $0.40 per cluster-hour
  - Deletes itself after 30 idle minutes
  - Plan: 20 hours, about $10 of $300 credit
- Small line at the bottom, left-aligned, in grey: Used so far: [hours from docs/COSTS.md] cluster-hours

**Speaker notes**

> The cluster is small on purpose: one master and three workers, each with two virtual CPUs and eight gigabytes of memory. That is 8 of the 12 virtual CPUs a free-trial project may run. One command creates it in about six minutes, and another deletes it in about one. To vary the number of nodes we do not resize the cluster. We vary the active executors: one, two or three executors of two cores. Each of them fills exactly one worker, and we checked that on the real cluster. Their memory is sized from what the live cluster reports. The cost stays low because the cluster exists only while we use it. It costs about forty cents an hour, it deletes itself after thirty idle minutes, and the whole plan is twenty cluster-hours: about ten dollars of a three-hundred-dollar credit.

## Slide 11 of 11: Lessons and conclusions

Alex speaks for 30 seconds.

**Purpose.** The last slide of the talk: three lessons that another team could reuse, and our result in one line.

**Layout.** The title at the top. Below it two columns. The left column is wider, about 60% of the width, with the heading "Lessons" and three numbered lines. The right column has the heading "Result" and two lines. Headings in the accent colour. Nothing else on the slide.

**On the slide**

- Title: Lessons and conclusions
- Left column, heading "Lessons":
  1. Stage the data once: measure your system, not the archive
  2. Agree on contracts and a small test dataset first
  3. Test on the real thing early: defaults will surprise you
- Right column, heading "Result":
  - [Speedup with 3 workers, and what limited it]
  - [Total cost in dollars and cluster-hours]

**Speaker notes**

> Three lessons. Stage the data once, so that the benchmarks measure your system and not the archive. Agree on contracts and a small test dataset first, so that four people can build in parallel. And test on the real thing early, because defaults will surprise you. Our result: [one sentence with the measured speedup at 3 workers and what limited it]. All of it cost [total] dollars. Thank you.

## Where the numbers come from

| Number | Source |
| --- | --- |
| 64 scenes, 16 GB, four tiles, tiers of 1, 4, 16 and 64 | `DATASETS.md` |
| 1 master, 3 workers, e2-standard-2, 8 of 12 vCPUs | `config/project.yaml`; read from the project on 7 December 2026 |
| About 6 minutes up, about 1 down | Two real cluster sessions on 7 December 2026 (`infra/README.md`) |
| One 2-core executor fills one worker | The cluster check on the real cluster, 7 December 2026 (pull request 4) |
| About $0.40 per hour; 20 hours, about $10 of $300 | `docs/PLAN.md`, section 8. Check the prices again before the talk |
| Deletes itself after 30 idle minutes | `config/project.yaml`, `cluster.max_idle` |
