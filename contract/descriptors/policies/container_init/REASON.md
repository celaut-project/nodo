# Settings of the start of a process

How the node starts a process of the service, how it continues one on a state that it kept (after a hibernation), where the service reads the notices of the node, the guest kernel that the instance boots, and the file where the node writes the ConfigurationFile of the instance.

Class: `setting`.

## Places

`Service.Container.Init.policies`: a requirement for the node that runs the service.

## Value

The formal of each setting gives the form of its value and its default when it is absent.
See `../REASON.md` for the rules of all the settings.

## Notes

A node refuses a policy in this place that it does not know.

## Other policies for the configuration file

In the file of `config-file`, each descriptor is only its id, and the file has no
descriptor. The developer of the service includes the descriptors that the service needs.
So the file is small, and the node loads no document to write it.

A service that needs the content of a descriptor that it does not have cannot use
`config-file`. It needs another policy, very similar to this one: for example, one whose
file has the complete bibliographies. There is room for such policies in the node, and the
contract keeps the fields that they need (`ConfigurationFile.bibliography`,
`NetworkResolution.bibliography` and `Configuration.bibliography`). Each one is a new
descriptor in this folder, with its own name. It is not an option of `config-file`. No such
policy exists now, because no service needs one.

A second example is a policy whose file gives the offer of the start
(`Configuration.offer`). The file of `config-file` does not have it: the offer is signed
bytes that hold complete descriptors, and to change them to ids breaks the signature.

A node can support more than one of these policies at the same time. Each service names the
one that it needs.
