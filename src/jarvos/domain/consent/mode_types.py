from enum import Enum


class Modes(str, Enum):
    READ_ONLY = "READ_ONLY"
    MIN_ACTIONS = "MIN_ACTIONS"
    CONTROLLED = "CONTROLLED"
    NANNY = "NANNY"
    MEMORY_ANALYSIS = "MEMORY_ANALYSIS"
    FREE = "FREE"
