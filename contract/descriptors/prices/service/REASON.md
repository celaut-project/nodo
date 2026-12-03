# Prices of a service

What a service charges a caller for the use of one of its slots: each call, each byte,
a subscription.

Class: `rate`.

## Places

`Service.Api.Slot.rates`: for the callers of the service. A node does not read it and
does not charge it.

## Value

An `Amount` in MU for one unit of the formal.

## Where a rate applies

The formal says what is charged and does not name a protocol. Two fields of `Rate` say
where it applies:

- `target`: one branch of the tree of `Service.Api.Slot.protocol`, from a root to a layer,
  one `Descriptor` for each layer. A rate for a layer applies also to the layers above
  it. An empty target is the whole slot.
- `scope`: where in the layer of the target. The formal of that layer defines it (for
  example the name of a method). A formal that has no scope says `scope=none`.

A new charge model is one descriptor in this folder, valid for every protocol. Do not
write one descriptor for each protocol.

If more than one rate with the same formal applies to a call, the rate with the longest
target is used, and then the rate with a scope over the rate with an empty scope.

## Files

- `call`: the price of one call.
- `unlimited-hour`: the price of one hour of use, with no charge for each call.
