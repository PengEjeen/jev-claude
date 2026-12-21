import json
import re
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_network
from typing import Any, Callable, Optional, TypeVar, Union, overload
from uuid import UUID

from ._base import DirtyEquals
from ._utils import Omit, plain_repr

try:
    from typing import Literal
except ImportError:
    from typing_extensions import Literal  # type: ignore[misc]


class IsUUID(DirtyEquals[UUID]):
    """
    A class that checks if a value is a valid UUID, optionally checking UUID version.
    """

    def __init__(self, version: Literal[None, 1, 2, 3, 4, 5] = None):
        """
        Args:
            version: The version of the UUID to check, if omitted, all versions are accepted.

        ```py title="IsUUID"
        import uuid
        from dirty_equals import IsUUID

        assert 'edf9f29e-45c7-431c-99db-28ea44df9785' == IsUUID
        assert 'edf9f29e-45c7-431c-99db-28ea44df9785' == IsUUID(4)
        assert 'edf9f29e45c7431c99db28ea44df9785' == IsUUID(4)
        assert 'edf9f29e-45c7-431c-99db-28ea44df9785' != IsUUID(5)
        assert uuid.uuid4() == IsUUID(4)
        ```
        """
        self.version = version
        super().__init__(version or plain_repr('*'))

    def equals(self, other: Any) -> bool:
        if isinstance(other, UUID):
            uuid = other
        elif isinstance(other, str):
            uuid = UUID(other)
            if self.version is not None and uuid.version != self.version:
                return False
        else:
            return False

        if self.version:
            return uuid.version == self.version
        else:
            return True


AnyJson = object
JsonType = TypeVar('JsonType', AnyJson, Any)


class IsJson(DirtyEquals[JsonType]):
    """
    A class that checks if a value is a JSON object, and check the contents of the JSON.
    """

    @overload
    def __init__(self, expected_value: JsonType = AnyJson):
        ...

    @overload
    def __init__(self, **expected_kwargs: Any):
        ...

    def __init__(self, expected_value: JsonType = AnyJson, **expected_kwargs: Any):
        """
        Args:
            expected_value: Value to compare the JSON to, if omitted, any JSON is accepted.
            **expected_kwargs: Keyword arguments forming a dict to compare the JSON to,
                `expected_value` and `expected_kwargs` may not be combined.

        As with any `dirty_equals` type, types can be nested to provide more complex checks.

        !!! note
            Like [`IsInstance`][dirty_equals.IsInstance], `IsJson` can be parameterized or initialised with a value -
            `IsJson[xyz]` is exactly equivalent to `IsJson(xyz)`.

            This allows usage to be analogous to type hints.


        ```py title="IsJson"
        from dirty_equals import IsJson, IsStrictDict, IsPositiveInt

        assert '{"a": 1, "b": 2}' == IsJson
        assert '{"a": 1, "b": 2}' == IsJson(a=1, b=2)
        assert '{"a": 1}' != IsJson(a=2)
        assert 'invalid json' != IsJson
        assert '{"a": 1}' == IsJson(a=IsPositiveInt)
        assert '"just a quoted string"' == IsJson('just a quoted string')

        assert '{"a": 1, "b": 2}' == IsJson[IsStrictDict(a=1, b=2)]
        assert '{"b": 2, "a": 1}' != IsJson[IsStrictDict(a=1, b=2)]
        ```
        """
        if expected_kwargs:
            if expected_value is not AnyJson:
                raise TypeError('IsJson requires either an argument or kwargs, not both')
            self.expected_value: Any = expected_kwargs
        else:
            self.expected_value = expected_value
        super().__init__(plain_repr('*') if expected_value is AnyJson else expected_value)

    def __class_getitem__(cls, expected_type: JsonType) -> 'IsJson[JsonType]':
        return cls(expected_type)

    def equals(self, other: Any) -> bool:
        if isinstance(other, (str, bytes)):
            v = json.loads(other)
            if self.expected_value is AnyJson:
                return True
            else:
                return v == self.expected_value
        else:
            return False


class FunctionCheck(DirtyEquals[Any]):
    """
    Use a function to check if a value "equals" whatever you want to check
    """

    def __init__(self, func: Callable[[Any], bool]):
        """
        Args:
            func: callable that takes a value and returns a bool.

        ```py title="FunctionCheck"
        from dirty_equals import FunctionCheck

        def is_even(x):
            return x % 2 == 0

        assert 2 == FunctionCheck(is_even)
        assert 3 != FunctionCheck(is_even)
        ```
        """
        self.func = func
        super().__init__(plain_repr(func.__name__))

    def equals(self, other: Any) -> bool:
        return self.func(other)


IP = TypeVar('IP', IPv4Address, IPv4Network, IPv6Address, IPv6Network, Union[str, int, bytes])


class IsIP(DirtyEquals[IP]):
    """
    A class that checks if a value is a valid IP address, optionally checking IP version, netmask.
    """

    def __init__(self, *, version: Literal[None, 4, 6] = None, netmask: Optional[str] = None):
        """
        Args:
            version: The version of the IP to check, if omitted, versions 4 and 6 are both accepted.
            netmask: The netmask of the IP to check, if omitted, any netmask is accepted. Requires version.

        ```py title="IsIP"
        from ipaddress import IPv4Address, IPv6Address, IPv4Network
        from dirty_equals import IsIP

        assert '179.27.154.96' == IsIP
        assert '179.27.154.96' == IsIP(version=4)
        assert '2001:0db8:0a0b:12f0:0000:0000:0000:0001' == IsIP(version=6)
        assert IPv4Address('127.0.0.1') == IsIP
        assert IPv4Network('43.48.0.0/12') == IsIP
        assert IPv6Address('::eeff:ae3f:d473') == IsIP
        assert '54.43.53.219/10' == IsIP(version=4, netmask='255.192.0.0')
        assert '54.43.53.219/10' == IsIP(version=4, netmask=4290772992)
        assert '::ffff:aebf:d473/12' == IsIP(version=6, netmask='fff0::')
        assert 3232235521 == IsIP
        ```
        """
        self.version = version
        if netmask and not self.version:
            raise TypeError('To check the netmask you must specify the IP version')
        self.netmask = netmask
        super().__init__(version=version or Omit, netmask=netmask or Omit)

    def equals(self, other: Any) -> bool:

        if isinstance(other, (IPv4Network, IPv6Network)):
            ip = other
        elif isinstance(other, (str, bytes, int, IPv4Address, IPv6Address)):
            ip = ip_network(other, strict=False)
        else:
            return False

        if self.version:
            if self.netmask:
                version_check = self.version == ip.version
                address_format = {4: IPv4Address, 6: IPv6Address}[self.version]
                netmask_check = int(address_format(self.netmask)) == int(ip.netmask)
                return version_check and netmask_check
            elif self.version != ip.version:
                return False

        return True


class IsCreditCard(DirtyEquals[str]):
    """
    Validates credit card numbers using the Luhn algorithm with optional issuer-specific checks.

    Supports string or integer inputs, ignores common formatting (spaces and dashes), and can
    restrict to a specific issuer (e.g., 'Visa', 'Mastercard', 'AmericanExpress').
    """

    try:
        from typing import Literal as _Literal
    except Exception:  # pragma: no cover - fallback for older Python versions
        from typing_extensions import Literal as _Literal  # type: ignore

    Issuer = _Literal['Visa', 'Mastercard', 'AmericanExpress']

    def __init__(self, issuer: Issuer = None):  # type: ignore[assignment]
        """
        Args:
            issuer: Optional issuer/brand to validate against. Supported: 'Visa', 'Mastercard', 'AmericanExpress'.

        Examples:
            >>> from dirty_equals import IsCreditCard
            >>> '4111 1111 1111 1111' == IsCreditCard
            True
            >>> '4111-1111-1111-1111' == IsCreditCard('Visa')
            True
            >>> 4111111111111111 == IsCreditCard['Visa']
            True
            >>> '378282246310005' == IsCreditCard('AmericanExpress')
            True
            >>> '5555555555554444' == IsCreditCard('Mastercard')
            True
            >>> '5555555555554444' == IsCreditCard('Visa')
            False
        """
        self.issuer = issuer
        super().__init__(issuer=plain_repr(issuer) if issuer else Omit)

    @classmethod
    def __class_getitem__(cls, issuer: 'IsCreditCard.Issuer') -> 'IsCreditCard':
        return cls(issuer)

    def equals(self, other: Any) -> bool:
        # normalize input
        if isinstance(other, int):
            if other < 0:
                return False
            num = str(other)
        elif isinstance(other, str):
            s = other.strip()
            # remove spaces and dashes
            num = s.replace(' ', '').replace('-', '')
        else:
            return False

        if not num or not num.isdigit():
            return False

        # issuer-specific check (prefix and length) if provided
        if self.issuer is not None:
            if not self._matches_issuer(num, self.issuer):
                return False
        else:
            # If no issuer specified, still ensure number looks like a plausible PAN length
            if not self._plausible_length(num):
                return False

        # Luhn checksum validation
        if not self._luhn_valid(num):
            return False

        return True

    # Helper methods
    @staticmethod
    def _plausible_length(num: str) -> bool:
        # Common PAN lengths: 12-19; but most issuers use 13-19. We'll use 12-19 to be permissive
        # and rely on Luhn for mathematical validity, while also catching too-short/too-long.
        n = len(num)
        return 12 <= n <= 19

    @staticmethod
    def _luhn_valid(num: str) -> bool:
        total = 0
        reverse_digits = num[::-1]
        for i, ch in enumerate(reverse_digits):
            d = ord(ch) - 48  # faster than int(ch)
            if i % 2 == 1:
                d *= 2
                if d > 9:
                    d -= 9
            total += d
        return total % 10 == 0

    @classmethod
    def _matches_issuer(cls, num: str, issuer: 'IsCreditCard.Issuer') -> bool:  # type: ignore[override]
        length = len(num)
        if issuer == 'Visa':
            # Prefix 4; lengths 13, 16, 19
            return num.startswith('4') and length in (13, 16, 19)
        elif issuer == 'Mastercard':
            # Prefix 51-55 or 2221-2720; length 16
            if length != 16:
                return False
            p2 = int(num[:2])
            if 51 <= p2 <= 55:
                return True
            p4 = int(num[:4])
            return 2221 <= p4 <= 2720
        elif issuer == 'AmericanExpress':
            # Prefix 34 or 37; length 15
            return length == 15 and (num.startswith('34') or num.startswith('37'))
        else:
            # Unknown issuer string: reject to avoid silent acceptance
            return False
class IsHash(DirtyEquals[str]):
    """
    A class that checks if a value is a valid cryptographic hash for the specified algorithm.
    """

    # Hash algorithm specifications: (length, case_sensitive)
    _ALGORITHMS = {
        'md5': 32,
        'sha1': 40,
        'sha224': 56,
        'sha256': 64,
        'sha384': 96,
        'sha512': 128,
    }

    def __init__(self, algorithm: str):
        """
        Args:
            algorithm: The hash algorithm to validate against (md5, sha1, sha224, sha256, sha384, sha512).

        ```py title="IsHash"
        from dirty_equals import IsHash

        assert 'd41d8cd98f00b204e9800998ecf8427e' == IsHash('md5')
        assert 'da39a3ee5e6b4b0d3255bfef95601890afd80709' == IsHash('sha1')
        assert 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855' == IsHash('sha256')
        assert 'invalid' != IsHash('md5')
        ```
        """
        algorithm = algorithm.lower()
        if algorithm not in self._ALGORITHMS:
            raise ValueError(f'Unsupported hash algorithm: {algorithm}. Supported algorithms: {", ".join(self._ALGORITHMS.keys())}')
 
        self.algorithm = algorithm
        self.expected_length = self._ALGORITHMS[algorithm]
        super().__init__(algorithm)

    def equals(self, other: Any) -> bool:
        if not isinstance(other, str):
            return False
 
        # Check length
        if len(other) != self.expected_length:
            return False
 
        # Check if it's a valid hexadecimal string (case insensitive)
        return bool(re.match(r'^[0-9a-fA-F]+$', other))
class IsColor(DirtyEquals[str]):
    """
    A class that checks if a value is a valid color code in hex, RGB, or HSL format.
    """

    def __init__(self, format: Literal[None, 'hex', 'rgb', 'hsl'] = None):
        """
        Args:
            format: The color format to validate against. If None, accepts any valid format.

        ```py title="IsColor"
        from dirty_equals import IsColor

        # Hex colors
        assert '#FF5733' == IsColor
        assert '#f57' == IsColor
        assert 'FF5733' == IsColor('hex')
        assert '#FF5733' == IsColor('hex')
 
        # RGB colors
        assert 'rgb(255, 87, 51)' == IsColor
        assert 'rgb(255,87,51)' == IsColor('rgb')
        assert 'rgb(100%, 34%, 20%)' == IsColor('rgb')
 
        # HSL colors
        assert 'hsl(14, 100%, 60%)' == IsColor
        assert 'hsl(14,100%,60%)' == IsColor('hsl')
        assert 'hsl(14deg, 100%, 60%)' == IsColor('hsl')
 
        # Invalid colors
        assert 'not-a-color' != IsColor
        assert '#GG5733' != IsColor('hex')
        assert 'rgb(300, 87, 51)' != IsColor('rgb')
        ```
        """
        self.format = format
 
        # Regex patterns for different color formats
        self._hex_pattern = re.compile(r'^#?([0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$')
        self._rgb_pattern = re.compile(r'^rgb\(\s*(\d{1,3}|100%|\d{1,2}%)\s*,\s*(\d{1,3}|100%|\d{1,2}%)\s*,\s*(\d{1,3}|100%|\d{1,2}%)\s*\)$')
        self._hsl_pattern = re.compile(r'^hsl\(\s*(\d{1,3}(?:deg)?)\s*,\s*(\d{1,3}%)\s*,\s*(\d{1,3}%)\s*\)$')
 
        super().__init__(format or plain_repr('*'))

    def equals(self, other: Any) -> bool:
        if not isinstance(other, str):
            return False
 
        other = other.strip()
 
        if self.format == 'hex':
            return self._is_valid_hex(other)
        elif self.format == 'rgb':
            return self._is_valid_rgb(other)
        elif self.format == 'hsl':
            return self._is_valid_hsl(other)
        else:
            # No specific format, check all formats
            return (self._is_valid_hex(other) or 
                   self._is_valid_rgb(other) or 
                   self._is_valid_hsl(other))
 
    def _is_valid_hex(self, value: str) -> bool:
        return bool(self._hex_pattern.match(value))
 
    def _is_valid_rgb(self, value: str) -> bool:
        match = self._rgb_pattern.match(value)
        if not match:
            return False
 
        # Validate RGB values
        for component in match.groups():
            if component.endswith('%'):
                # Percentage value
                percent = int(component[:-1])
                if percent < 0 or percent > 100:
                    return False
            else:
                # Integer value
                val = int(component)
                if val < 0 or val > 255:
                    return False
 
        return True
 
    def _is_valid_hsl(self, value: str) -> bool:
        match = self._hsl_pattern.match(value)
        if not match:
            return False
 
        hue_str, sat_str, light_str = match.groups()
 
        # Validate hue (0-360)
        hue = int(hue_str.replace('deg', ''))
        if hue < 0 or hue > 360:
            return False
 
        # Validate saturation and lightness (0-100%)
        sat = int(sat_str[:-1])  # Remove %
        light = int(light_str[:-1])  # Remove %
 
        if sat < 0 or sat > 100 or light < 0 or light > 100:
            return False
 
        return True


