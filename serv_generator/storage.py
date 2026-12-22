"""Storage dispatch; local SQLite remains compatible with prior deployments."""
from cloud_storage import cloud
from . import local_storage as local
from . import mongo_storage as remote
Conflict=local.Conflict
def backend():return remote if cloud() else local
def load(*a,**k):return backend().load(*a,**k)
def save(*a,**k):return backend().save(*a,**k)
def listing(*a,**k):return backend().listing(*a,**k)
def attach(*a,**k):return backend().attach(*a,**k)
def remove(*a,**k):return backend().remove(*a,**k)
def file(*a,**k):return backend().file(*a,**k)
