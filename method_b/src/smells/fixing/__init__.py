"""Code for Part 2 (and Part 1b): prompt checks, LLM reviews, cross-file fixes and iterative repair.

Not used by Part 1a. It is kept out of core/ and generation/ so that the Part 1a generation
hash doesn't change. `smells iterate` saves its own hashes of core/, fixing/ and eval/ in each
run's summary.json. Add this package to runset.PIPELINE_DIRS before freezing Part 1b.
"""
