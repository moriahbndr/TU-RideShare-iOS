const express = require("express");

/**
 * Represents a user within TURServer
 * @typedef {Object} User
 * @property {number} id
 * @property {string} fName
 * @property {string} lName
 * @property {string} tuId
 * @property {boolean} isSharing
 * @property {{ latitude: number, longitude: number }} location
 * @property {boolean} verified
 */

const app = express();
app.use(express.json());

/** @type {Map<number, User>} */
const users = new Map([
  [
    1,
    {
      id: 1,
      fName: "Ada",
      lName: "Lovelace",
      tuId: "0766253",
      isSharing: true,
      location: { latitude: 51.5007, longitude: -0.1246 },
      verified: true,
    },
  ],
  [
    2,
    {
      id: 2,
      fName: "Alan",
      lName: "Turing",
      tuId: "0824491",
      isSharing: false,
      location: { latitude: 52.2053, longitude: 0.1218 },
      verified: false,
    },
  ],
]);

/** @typedef {{
 *   tuId: string,
 *   imageUrl: string,
 *   status: "pending" | "approved" | "rejected",
 *   submittedAt: string,
 *   completedAt?: string
 * }} ValidationRequest
 */

/** @type {Map<string, ValidationRequest>} */
const validations = new Map([
  [
    "0766253",
    {
      tuId: "0766253",
      imageUrl: "https://example.com/uploads/ada-id.png",
      status: "approved",
      submittedAt: new Date(Date.now() - 1000 * 60 * 60 * 5).toISOString(),
      completedAt: new Date(Date.now() - 1000 * 60 * 60 * 4).toISOString(),
    },
  ],
  [
    "0824491",
    {
      tuId: "0824491",
      imageUrl: "https://example.com/uploads/alan-id.png",
      status: "pending",
      submittedAt: new Date(Date.now() - 1000 * 60 * 10).toISOString(),
    },
  ],
]);

const getUser = (id) => {
  const parsedId = Number(id);
  if (Number.isNaN(parsedId)) {
    return { error: `Invalid id '${id}'. Id must be a number.` };
  }

  const user = users.get(parsedId);
  if (!user) {
    return { error: `User with id '${parsedId}' not found.` };
  }

  return { user };
};

const getUserByTuId = (tuId) => {
  const user = Array.from(users.values()).find((entry) => entry.tuId === tuId);
  if (!user) {
    return { error: `User with tuId '${tuId}' not found.` };
  }

  return { user };
};

app.get("/users", (req, res) => {
  let result = Array.from(users.values());
  if (typeof req.query.verified !== "undefined") {
    const shouldBeVerified = req.query.verified === "true";
    result = result.filter((user) => user.verified === shouldBeVerified);
  }

  if (typeof req.query.isSharing !== "undefined") {
    const shouldBeSharing = req.query.isSharing === "true";
    result = result.filter((user) => user.isSharing === shouldBeSharing);
  }

  return res.json(result);
});

app.get("/users/:id", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }

  return res.json(user);
});

app.get("/users/next-id", (_req, res) => {
  const nextId =
    users.size === 0
      ? 1
      : Math.max(
          ...Array.from(users.values()).map((user) => Number(user.id) || 0)
        ) + 1;
  return res.json({ nextId });
});

app.get("/validations", (req, res) => {
  let result = Array.from(validations.values());
  if (req.query.status) {
    result = result.filter((entry) => entry.status === req.query.status);
  }
  return res.json(result);
});

app.post("/validations/:tuId/decision", (req, res) => {
  const { tuId } = req.params;
  const record = validations.get(tuId);
  if (!record) {
    return res
      .status(404)
      .json({ error: `Validation for tuId '${tuId}' not found.` });
  }

  const { verified } = req.body;
  if (typeof verified !== "boolean") {
    return res.status(400).json({ error: "verified must be a boolean." });
  }

  const { error, user } = getUserByTuId(tuId);
  if (error) {
    return res.status(404).json({ error });
  }

  user.verified = verified;
  users.set(user.id, user);

  record.status = verified ? "approved" : "rejected";
  record.completedAt = new Date().toISOString();
  validations.set(tuId, record);

  return res.json({ user, validation: record });
});

app.patch("/users/:id/location", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }

  const { latitude, longitude } = req.body;
  if (
    typeof latitude !== "number" ||
    typeof longitude !== "number" ||
    Number.isNaN(latitude) ||
    Number.isNaN(longitude)
  ) {
    return res
      .status(400)
      .json({ error: "latitude and longitude must be numbers." });
  }

  user.location = { latitude, longitude };
  users.set(user.id, user);
  return res.json(user);
});

app.get("/users/:id/health", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }

  return res.json({
    status: "ok",
    id: user.id,
    verified: user.verified,
    isSharing: user.isSharing,
    location: user.location,
  });
});

app.post("/users/:id/validate", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }

  const { verified } = req.body;
  if (typeof verified !== "boolean") {
    return res.status(400).json({ error: "verified must be a boolean." });
  }

  user.verified = verified;
  users.set(user.id, user);
  return res.json(user);
});

app.post("/users/:id/toggle-sharing", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }

  user.isSharing = !user.isSharing;
  users.set(user.id, user);
  return res.json(user);
});

app.get("/health", (_req, res) => {
  return res.json({
    status: "ok",
    uptimeSeconds: process.uptime(),
    userCount: users.size,
  });
});

const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  console.log(`TURServer running on port ${PORT}`);
});
