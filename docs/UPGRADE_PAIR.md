# Why the upgrade check uses a locally built banking pair (checked 2026-12-14)

## Official Sauce releases: no upgradeable pair among those checked

Downloaded from https://github.com/saucelabs/my-demo-app-android/releases, certificate read with
`apksigner verify --print-certs` (build-tools 34.0.0). All are debug-signed, each with a different key.

| Release | APK SHA-256 | Signer certificate SHA-256 |
| --- | --- | --- |
| 2.3.0 (27) | `bd3a3d6f2d50e076b2701ed2cc6a0ca82157b40a7033cf5be9f5d084b6591ec8` | `5027cd6629f2330e7cb78989d0de20c56efd706a8cbeef9fb7a5d880122579e0` |
| 2.2.0 (25), pinned default | `318ef64bdcaff18e576d962ab1f557e0a2683b9b5210a6bb6b25cb0caeef62b4` | `67f24a8580c5a51a486665d8ba424e0a1e6cbc50cad62510203bb081528e5462` |
| 2.1.0 (24) | `f1bb8dafc9cdb9fe0730d98ae80cd271d14aace1c9117f08faf32e0af4b1205b` | `c3871e34eb8b86fa58a897bf3b73957b55aca10d33d423fc10d99db49a89eed3` |
| 2.0.2 (23) | `a61acf36adfc9844ac37a2b09d0187e7218430163bdab6c7f9e397d91f6a90a4` | `ea01407327d0b1c71b356f8491e14989320d146ee7ad1b1050eac4028574ec15` |
| 2.0.1 (22) | `97a8cf581b27200a31a4bdec04b39045974b4bf18d9ab94087727f5d9b2c523d` | `ae63305402c218672aee318b5c3d57f22ec8a3fd5f9112e55c1ac6b3cb54894b` |
| 2.0.0 (21) | `71821faed625d5228bb2d102bc9178d7edfb7518151c2cc474e5692f071a9311` | `28a6de898f21eaf8964b06ae19d524510b690c7c26a9b4e84c5d353c1f54201a` |
| 1.0.17 (20) | `5713d79cfb1811287f170ec360efd9d55a020fa63c0f48560872c1ea1cc45277` | `c0e9a2bc5a056bef535fb08b5cd4f02e8a6ba9d52d68263061bb4fe2b64d8188` |

Older releases (1.0.0 to 1.0.16) were not checked.

## Sauce keeps no user data (source at tag 2.2.0, `_ref/my-demo-app-android`)

- Cart, checkout info and the login flag are fields of the in-memory `utils/SingletonClass`.
- `PrefManager` (SharedPreferences) has no user outside its own file.
- The Room database holds the product catalog the app seeds itself; `insertPerson` is never called.

## The pair used: a locally built version-bump build, not an official release

- Old: the pinned `apk/banking/bank-app-demo-1.0-1.apk`, 1.0 (1), unchanged.
- New: `apk/banking/bank-app-demo-1.1-2.apk`, 1.1 (2), SHA-256
  `b2da6a2bf4cfa1da0da17494f6bf6e879f43f3d8199cfa9c8eac74e5678c9c16`, from `scripts/build_upgrade_apk.ps1`.
- Same source and patch, built from a copy (`.cache/banking-1.1`); only versionCode/versionName differ.
- Same signer for both: `0bff66043efc1cd2067049973bb0808cedfc69d1add0c336e0decea28cf379dc`.

`scripts/upgrade_check.ps1` with this pair shows that the in-place upgrade keeps user data. It does not exercise any data migration,
because the application code is the same.
