"""Bind existing authenticated Context delivery to a one-job Worker transport.

No API enables this transport. The caller must already possess the existing
LocalContextDelivery authorization closure and the administrator-created IPC
channel. Source/Claim/approval/Knowledge leases remain in verification_execution.
"""
from .verification_execution import LocalContextDelivery
from .worker_channel import WorkerChannel


class DedicatedWorkerDelivery(LocalContextDelivery):
    runner_kind = 'DEDICATED_WORKER_DEVELOPMENT_TEST_ONLY'

    @classmethod
    def connect(cls, delivery, sock):
        if (type(delivery) is not LocalContextDelivery or hasattr(delivery,'_bound_package')
                or getattr(delivery,'_worker_channel_transferred',False)):
            raise ValueError('Fresh authenticated canonical Context delivery required')
        delivery.check()
        value=cls.__new__(cls)
        value.__dict__.update(delivery.__dict__)
        value._authorization_source=delivery
        delivery._worker_channel_transferred=True
        value.transport=WorkerChannel(sock)
        value.runner_identity={'worker_uid':996,'worker_gid':988,
            'launcher':'FROZEN_ONE_JOB_SYSTEMD_TRANSPORT','activation':'DEVELOPMENT_ONLY',
            'credential_isolation':'NOT_PROVEN','provider':'NONE'}
        return value

    def check(self):
        self._authorization_source.check()
        return super().check()

    def run_sandbox(self,source,**kwargs):
        return self.transport.run(source,**kwargs)
