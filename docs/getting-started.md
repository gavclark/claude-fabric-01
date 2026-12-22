# Getting started

Load the example customer files from Landing to Silver on your own machine.

## What you need

- Docker Desktop, running
- This repository

You don't need Python, Java, Spark or a Fabric workspace.

## Step 1: Build the image

```powershell
docker compose build
```

The first build downloads Spark and takes a few minutes. Later builds are quicker.

## Step 2: Check the configuration

```powershell
docker compose run --rm app fabric-framework validate
```

You should see `1 entities valid` and a version number.

## Step 3: See what will run

```powershell
docker compose run --rm app fabric-framework plan
```

This lists each step in order. It doesn't load anything.

## Step 4: Load the first file

Put the file into Landing:

```powershell
docker compose run --rm app fabric-framework land crm.customer examples/data/customer_day1.csv --extract-ts 2026-12-01T18:00:00Z
```

Then run the framework:

```powershell
docker compose run --rm app fabric-framework run
```

Both nodes should say `succeeded`. Spark also prints some warnings as it starts, which you can ignore.

## Step 5: Load the second file

It changes customer 2 and adds customer 4.

```powershell
docker compose run --rm app fabric-framework land crm.customer examples/data/customer_day2.csv --extract-ts 2026-12-02T18:00:00Z
```

```powershell
docker compose run --rm app fabric-framework run
```

## Step 6: Look at the result

```powershell
docker compose run --rm app python examples/show.py
```

There are four customers. Customer 2 has status `I`, the later of its two changes. Names and emails show as `***`.

## Step 7: Run it again

```powershell
docker compose run --rm app fabric-framework run
```

Both nodes say `skipped`, because there's nothing new.

## Start again from empty

This deletes the local demo data:

```powershell
docker compose down --volumes
```

## Next

[Add your own entity](configuration.md).
