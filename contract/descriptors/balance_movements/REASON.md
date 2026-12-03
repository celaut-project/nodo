# Kinds of movement of a balance

What a movement of a balance is: a payment, a charge, the start of a child, the stop of an
account. The formal of a kind says what the movement means and the form of its value. The
value holds the data of the cause of the movement.

Class: `movement-kind`.

## Places

`BalanceMovement.kind`: an announcement. The node signs the statement that holds it. A
reader keeps the movement of a kind that it does not know. It checks its chain, its seq and
its amount, and it cannot match the movement to a cause. A negative amount of such a
movement is a charge that the reader cannot verify. It is not proof of a fault.

## Value

The value of a kind is lines `key=value`, sorted by key, each line with the byte 10 at its
end, in UTF-8. A key that the movement has no use for is absent. A number is in base 10.
Each formal gives its keys and what each one means.

## The formal must give

`means`, the form of the value (`value`), and the amount that the kind allows when it is
not free (for example `amount=zero` for a movement that moves nothing). A formal that names
another kind names it by its id. Two kinds do not name each other: the later one names the
earlier one.
