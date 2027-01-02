# Unread classes

A dataclass may also hold what a program builds itself: a logger, a client, a `Decimal`. No config text gives one, and the field gets it from its default or from a Python dict. [Promises](../promises.md) says that a value fits when it has the declared type, and [errors](../errors.md) counted a type without a reader as a mistake, so `price: Decimal = Decimal("1.5")` blocked its whole class with "expected Decimal, got Decimal". The value is right there, so the first reading won.

**§ <a id="bca5y78ez">bca5y78ez</a> A field declared with a class that dataconf does not read, such as `Decimal` or `logging.Logger`, takes an instance of that class without reading it.**

- (a) A value that a config format can hold, such as a text, a number, a list or a null, is an instance of its own type alone, and not of a wider class that Python counts it in, such as `Hashable`.

- (b) If the value is no instance of the class, and the class has no dataclass below it, then the load refuses the value and says that dataconf does not read this type from text.

- (c) If a field declared as `object` is given anything that a config format can hold, then the load refuses it and points to `Any`.

When such an object is copied is in [layering](../layering.md) and [dataclasses](../dataclasses.md).

Converting the text, as `Decimal("1.5")` would, lost for now: each class would need a rule of its own, and no issue asks for one. A type with parameters that dataconf cannot check, such as `set[int]` or `Callable[[int], int]`, is refused with the same words, whatever the value. So is a name that Python gives to a function, such as `threading.RLock`. An instance of a `NamedTuple`, an `OrderedDict`, a `defaultdict` or a `Counter` is an object or a list for the load, which does not keep its class, and a field declared with that class refuses it. An enum member that is also a tuple stays a member (`test_enum_member_that_is_a_tuple`).

Every dataclass is a subclass of `object`. Read as an interface, the field would let `_type` build any dataclass that the process has imported, and run its constructor. `Any` takes what the config holds as plain data (`test_instance_of_a_class_without_text`, `test_text_for_a_class_without_text`, `test_object_points_to_any`).
