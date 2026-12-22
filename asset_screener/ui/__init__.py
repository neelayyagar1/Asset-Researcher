"""The screen's view layer: pure functions from data to markup.

Nothing in here imports Streamlit, for the reason Asset Researcher's
view layer does not: a renderer that is a pure function can be tested
without a server, so the conventions the product claims to follow are
assertions rather than screenshots.
"""
