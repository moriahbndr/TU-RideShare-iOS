const express = require("express");

/**
 * Represents a user within TURServer
 * @typedef {Object} User
 * @property {number} id
 * @property {string} fName
 * @property {string} lName
 * @property {string} TUiD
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
      TUiD: "TUR-0001",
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
      TUiD: "TUR-0002",
      isSharing: false,
      location: { latitude: 52.2053, longitude: 0.1218 },
      verified: false,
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

app.get("/users/:id", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }

  return res.json(user);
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

const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  console.log(`TURServer running on port ${PORT}`);
});
