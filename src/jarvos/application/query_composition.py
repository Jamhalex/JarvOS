"""Connect the query use case to its default local Data Core adapter."""

from functools import partial

from jarvos.application.query_engine import respond as respond_to_query
from jarvos.infrastructure.storage.runtime_data_core import get_default_data_core


respond = partial(respond_to_query, data_core_factory=get_default_data_core)
