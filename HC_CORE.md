# hc-core

The heating decision core of [HC Thermostat](https://github.com/Gyuszko55/hc-thermostat), as a plain Python package
with no dependencies. The Home Assistant integration and the standalone service (`hcd`, in preparation) both run it.

```python
from datetime import datetime, timezone
from hc_core.inputs import SampleTable, reading
from hc_core.model import HcConfig, Inputs, Reading
from hc_core.supervisor import Supervisor

now = datetime.now(timezone.utc)
states = SampleTable()
states.put("room", "21.4", now, {"unit_of_measurement": "°C"})
sup = Supervisor(HcConfig())
decision = sup.step(Inputs(now=now, indoor=reading(states, "room", now), outdoor=Reading(3.0)))
print(decision.reason, decision.output)
```

The version follows the integration's version. License: AGPL-3.0-only.
