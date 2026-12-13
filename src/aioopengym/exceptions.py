"""Asynchronous Python client for openGym."""


class OpenGymError(Exception):
    """Generic openGym exception."""


class OpenGymConnectionError(OpenGymError):
    """The openGym server cannot be reached."""


class OpenGymAuthenticationError(OpenGymError):
    """The openGym server does not accept the API token."""


class OpenGymRateLimitError(OpenGymError):
    """The API token used its request budget."""
