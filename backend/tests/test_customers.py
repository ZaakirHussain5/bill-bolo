"""Customer directory built from bills already on file."""


def _bill_with(client, name: str, phone: str, utterance: str):
    saved = client.patch("/api/bill/customer", json={"name": name, "phone": phone})
    assert saved.status_code == 200, saved.text
    said = client.post("/api/bill/utterance", json={"text": utterance})
    assert said.status_code == 200, said.text
    opened = client.post("/api/bill/new")
    assert opened.status_code == 200, opened.text


def test_customer_directory_groups_counts_and_search(client):
    _bill_with(client, "Ramesh Kumar", "9845012345", "one parle g")
    _bill_with(client, "Ramesh Kumar", "9845012345", "two kilo atta")
    _bill_with(client, "Rekha Stores", "9845067890", "one amul milk")

    listed = client.get("/api/customers")
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    assert [row["phone"] for row in rows] == ["9845067890", "9845012345"]
    rekha = rows[0]
    assert rekha["name"] == "Rekha Stores"
    assert rekha["bill_count"] == 1
    assert rekha["last_bill_id"]
    assert rekha["last_payable"]
    assert rekha["last_day_label"]
    ramesh = rows[1]
    assert ramesh["name"] == "Ramesh Kumar"
    assert ramesh["bill_count"] == 2
    assert ramesh["phone"] == "9845012345"

    both = client.get("/api/customers", params={"q": "98450"}).json()
    assert {row["name"] for row in both} == {"Ramesh Kumar", "Rekha Stores"}
    one = client.get("/api/customers", params={"q": "rekha"}).json()
    assert [row["name"] for row in one] == ["Rekha Stores"]
    assert client.get("/api/customers", params={"q": "zzzz"}).json() == []


def test_customer_directory_skips_blank_bills(client):
    said = client.post("/api/bill/utterance", json={"text": "one parle g"})
    assert said.status_code == 200, said.text
    assert client.get("/api/customers").json() == []


def test_customer_directory_stays_on_the_shared_shop(client):
    _bill_with(client, "Asha", "9845099999", "one sugar")
    assert len(client.get("/api/customers").json()) == 1
    client.cookies.clear()
    again = client.get("/api/customers")
    assert again.status_code == 200, again.text
    assert [row["name"] for row in again.json()] == ["Asha"]
