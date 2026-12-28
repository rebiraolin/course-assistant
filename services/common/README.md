# Common

Not a service. A small package copied into the images of the services that need
it, so the same code is not written four times.

- `auth.py`: asks Auth who sent a request, and checks the role
- `database.py`: opens the PostgreSQL connection pool and reports when it is down
- `events.py`: publishes events to Redis Streams and consumes them

It only contains what `contracts/README.md` and `contracts/asyncapi.yaml` say
every service must do the same way. Nothing about one component belongs here.
