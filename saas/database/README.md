# The SaaS database

One PostgreSQL server with two separate databases, `notes_production` and `notes_staging`.
It runs on the hub's laptop, the only one that is never unplugged. The app creates its own
tables when it starts.

You need this folder and Docker. Nothing else from the repository is used.

## Where to run it

Run it **inside a VM of our tenant that sits on a spoke of the hub's laptop**, rather than
directly on that laptop, for two reasons:

- The assignment says each layer may only use the API of the layer below, with a tenant
  account. A server started by hand on a cluster host goes around that.
- Installing Docker changes the firewall rules of a machine, which can break the cluster's own
  network on the hub.

If the team decides to run it on the laptop itself anyway, the commands are the same. Use it
only if Docker is already installed there, and write the choice in the team log.

## Set it up

1. Copy the repository to the machine and go to this folder:

   ```sh
   git clone https://github.com/izzudd-in/cloud-computing.git
   cd cloud-computing/saas/database
   ```

2. Find the address of this machine that the app's containers can reach. Do not use one that
   the whole campus can reach.

3. Start the server. Running this again changes nothing.

   ```sh
   DB_BIND=<address> ./db.sh up
   ```

4. Print the two connection strings. `<host>` is usually the same address:

   ```sh
   ./db.sh urls <host>
   ```

   They contain passwords. Put them in the GitHub repository's secrets
   `PRODUCTION_DATABASE_URL` and `STAGING_DATABASE_URL`, and nowhere else: not in the
   repository, not in a chat.

5. From a container in the tenant, check that the port is open: `nc -zv <host> 5432`.

The server starts again by itself after a reboot, as long as Docker does.

## Look after it

| Command | What it does |
| --- | --- |
| `./db.sh status` | Shows whether it runs, and the number of customers and notes |
| `./db.sh backup` | Saves both databases to `backups/` |
| `./db.sh restore <file> production` | Replaces a database with a backup, after asking |
| `./db.sh down` | Removes the server and keeps the data |

Make a backup before the demo and copy it to another machine. It contains customer data, so it
does not belong in the repository.

The passwords are created on first use and kept in `.secrets/`, which is not in git. If that
folder is lost, `./db.sh up` makes new ones and sets them. Then update the two GitHub secrets
and run the pipeline again.

## If it stops

The app does not need a restart. It shows a message while the database is away and works again
as soon as the database is back. Start it with `DB_BIND=<address> ./db.sh up`. The reason it
stopped is usually in `docker logs notes-db`.

This server is a single point of failure, which the report should say.
