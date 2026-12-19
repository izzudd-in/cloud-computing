# SaaS evidence

Files named `local-*` come from one laptop with local Docker and a stand-in for the PaaS CLI.
They show that the app behaves correctly, not that it ran on our cloud. Each file names the
commit it was made with. They are written by `saas/local/drill.py`, except `local-tests.txt`,
which is the output of `saas/scripts/test.sh`.

Still to be collected on the real cluster: two customers on the campus URL, the load-test graph,
usage at three levels, one pipeline run that reached production and one stopped by a failing
test, and the laptop pull.
