"use strict";

const { readFileSync } = require("node:fs");
const { InMemoryBus } = require(process.argv[2]);

const bus = new InMemoryBus();
bus.subscribe("order.created", (order) => process.stdout.write(JSON.stringify(order)));
bus.publish("order.created", JSON.parse(readFileSync(0, "utf8")));
