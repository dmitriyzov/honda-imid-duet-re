# Legal and scope

## What this repository contains

Observations about how the Honda **DUET** link and the **2012–14 iMID** behave: pinouts,
protocol framing, byte-level field tables, state-machine behaviour, and original tools
that decode captures **you took from your own vehicle**. All of it is our own description
of behaviour, written for interoperability, repair and research on our own vehicles.

## What it will never contain

- **No firmware images.** Not the stock radio's V850 image, not the iMID's QNX/ETFS
  image or any JCI update package, not extracted filesystems. These are copyrighted works
  of Honda, Mitsubishi Electric / Melco and Johnson Controls and are not ours to
  redistribute.
- **No bulk decompiler output.** Short excerpts appear where they are the subject of the
  commentary. Wholesale dumps do not.

Please do not open issues or pull requests asking for an image, and do not attach one.
They will be closed.

## Captures

The protocol here was decoded from logic-analyzer captures of a stock head unit driving
an iMID. Those raw capture files are the vehicle owner's own data and are not committed;
the findings derived from them are.

## Safety

This work touches the software and wiring of a vehicle's instrument cluster. Nothing here
is tested to any automotive standard. If you act on it, you are doing so on your own
vehicle, at your own risk, and you are responsible for verifying the result yourself
before relying on it.

No warranty, express or implied. Not affiliated with or endorsed by Honda, Mitsubishi
Electric or Johnson Controls.
