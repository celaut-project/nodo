# Facts

What a node attests about a device, about a start or about an address: the model of a
device, a stable id that a caller can select, where the device is, the devices that it
is linked to, the guest kernel that an instance boots, the time after which an address
can become incorrect.

This folder only holds one folder for each place of a list of facts. The folder of a
descriptor is its place (`../REASON.md`, rule 2.1).

## Rules for all the facts

- A reader keeps a fact that it does not know, and does not use it.
- The formal gives the form of the value. A group of members is one fact and a value (for
  example the PCI model `10de:2330`), not one descriptor for each member. A list of
  `Policy` has no repeated formal, so many members of one start (the models of two
  devices) are one fact whose value is the list.
