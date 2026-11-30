# Changelog

## [1.14.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.13.0...team-hermes-packages-react-v1.14.0) (2026-11-30)


### Features

* **react-components:** add hideCountsFor and facetStatsLabels to FacetSidebar ([30f1222](https://github.com/equinor/team-hermes-packages/commit/30f1222c024431552286e936dee9f0afa896cded))


### Bug Fixes

* **data-grid:** Render empty input as an empty string instead of `1970-01-01` ([78320a2](https://github.com/equinor/team-hermes-packages/commit/78320a29c152504a2e06568433914e3e83bb7ac3))
* **react:** link NavBar logo and name to home ([25271cc](https://github.com/equinor/team-hermes-packages/commit/25271cc101e84e38b3cbb8a9d205a5f58d2c8347))

## [1.13.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.12.0...team-hermes-packages-react-v1.13.0) (2026-11-26)


### Features

* autocomplete search component ([#120](https://github.com/equinor/team-hermes-packages/issues/120)) ([0f5ba9a](https://github.com/equinor/team-hermes-packages/commit/0f5ba9a4959a41f376f289466994198a3c592ae7))


### Bug Fixes

* `vp migrate` and resolve `jest-dom` discrepancy ([a7ee668](https://github.com/equinor/team-hermes-packages/commit/a7ee668f1b5b2f4971d42d8c91cfa4bc7d34f02b))

## [1.12.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.11.0...team-hermes-packages-react-v1.12.0) (2026-11-05)


### Features

* add link support to Chip ([e1ea36d](https://github.com/equinor/team-hermes-packages/commit/e1ea36d0fbbab99e81ff80a9f9daad082fbd69fe))
* **navbar:** add tooltip to color scheme button ([e1be3e7](https://github.com/equinor/team-hermes-packages/commit/e1be3e7cd090ec80b5f897b63eea10076f8e2c3c))
* **navbar:** replace color scheme toggle with Auto/Light/Dark popover ([5e183b8](https://github.com/equinor/team-hermes-packages/commit/5e183b8d69705cc7bf33d1d98704a02f8e3d8e54))
* **react-components:** add auto color scheme ([25d365e](https://github.com/equinor/team-hermes-packages/commit/25d365e378ea0110534d97dcfb8a4c9b72b532dd))


### Bug Fixes

* allow conditionally locking datagrid rows via isRowEditable ([1afc54c](https://github.com/equinor/team-hermes-packages/commit/1afc54c981396c902ddae039307e36caa39b28f9))
* cancel open editor and avoid throwing lookup when row is locked or missing ([cb20a50](https://github.com/equinor/team-hermes-packages/commit/cb20a502d51dcf66d5ac70b29c011b2842f7271d))
* datagrid sidebar visibility, smooth scroll and validation labels ([7fb40d5](https://github.com/equinor/team-hermes-packages/commit/7fb40d5f2605ec844b999d6b3eea62778bb5a2d7))
* **navbar:** clear stale version on URL changes ([3605f9d](https://github.com/equinor/team-hermes-packages/commit/3605f9d3711c09f467650465dff36efefd0ea437))
* **navbar:** handle version URLs and invalid data ([2a8a9e2](https://github.com/equinor/team-hermes-packages/commit/2a8a9e243f0d3c72d3d4823d7e0197dadda54576))
* **navbar:** keep theme sync when control is hidden ([2c2de8b](https://github.com/equinor/team-hermes-packages/commit/2c2de8b54faed20b7922eb961cc0f38131e28e00))
* **react-components:** handle non-serializable error values ([3648bfc](https://github.com/equinor/team-hermes-packages/commit/3648bfc4017f7a38b37861c34715434901076426))
* **react-components:** handle string and null-prototype errors ([420a6b7](https://github.com/equinor/team-hermes-packages/commit/420a6b771f7ecd5caa5e60d2b031ce637ffa7fd6))
* **react-components:** prevent duplicate exception telemetry ([7d48a68](https://github.com/equinor/team-hermes-packages/commit/7d48a6852e3f422e0c76aca8b56f0f1226575473))
* **react-components:** reconcile theme preferences ([77fd01c](https://github.com/equinor/team-hermes-packages/commit/77fd01c9dd8f299ffba175738b2cd0b5c6bda467))
* type Chip tooltip wrapper as a single element ([9e07817](https://github.com/equinor/team-hermes-packages/commit/9e07817686a771b9cdd14e9959ac0c469130df18))
* wrap focusable Chip link in tooltip ([45ac05f](https://github.com/equinor/team-hermes-packages/commit/45ac05f19c4f9a90501ae78a3f2f80236a238c41))

## [1.11.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.10.1...team-hermes-packages-react-v1.11.0) (2026-10-22)


### Features

* **facet:** add CollapsableSection, TermFilter and HistogramFilter ([e21f0ab](https://github.com/equinor/team-hermes-packages/commit/e21f0abf479ff1c91836bc76248d4f648225a65a))
* **facet:** add facet types and url filter codecs ([bd895fb](https://github.com/equinor/team-hermes-packages/commit/bd895fb84753e0dfbf4684ba72df54de4b889c24))
* **facet:** add FacetSidebar, overview docs and finder example ([7c8e300](https://github.com/equinor/team-hermes-packages/commit/7c8e300cf243728ca4e073d1c8f545d2f86efa41))
* **facet:** add filter hooks ([62a6ad7](https://github.com/equinor/team-hermes-packages/commit/62a6ad72c9707a78707aa04287e0d2e503f05525))
* **facet:** add GroupedFacetPicker ([5575751](https://github.com/equinor/team-hermes-packages/commit/55757514d710decb54bb065606d925a37444df37))
* **facet:** let useFinderPagination accept useUrlPagination options ([83d3a03](https://github.com/equinor/team-hermes-packages/commit/83d3a0388dabe8767e906e5216663e5688b320b0))
* **navbar:** make color scheme toggle accessible, add theme crossfade ([db87115](https://github.com/equinor/team-hermes-packages/commit/db87115ddf2016faf41bd9bc55b70763e5060b62))

## [1.10.1](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.10.0...team-hermes-packages-react-v1.10.1) (2026-10-15)


### Bug Fixes

* validate picked files against accept and report rejected files ([beb30a4](https://github.com/equinor/team-hermes-packages/commit/beb30a47a1471cc0053bb7df88cb2b02d5f2f612))

## [1.10.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.9.0...team-hermes-packages-react-v1.10.0) (2026-10-14)


### Features

* **scroll-area:** add ScrollArea component ([6827d70](https://github.com/equinor/team-hermes-packages/commit/6827d7057071d8e5675c2f21f2696a30f6a133fa))


### Bug Fixes

* filter dropped files in FileUploadInput by accept ([59eba17](https://github.com/equinor/team-hermes-packages/commit/59eba17e444f2ad2411c9ddebf38b0157816d496))

## [1.9.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.8.0...team-hermes-packages-react-v1.9.0) (2026-10-09)


### Features

* **access:** add permissions panel ([3f48da8](https://github.com/equinor/team-hermes-packages/commit/3f48da876744fe82684664f75ecf131f4384fb03))
* add WhatsNewPanel, ReleaseCard and parseReleaseNotes ([f55d8be](https://github.com/equinor/team-hermes-packages/commit/f55d8be26aeee2db8a089fcc5fc79afaff530bf5))
* allow for custom content in navbar ([75aadb2](https://github.com/equinor/team-hermes-packages/commit/75aadb28abe6761b278e85ac09fb6a7f62e76d2c))


### Bug Fixes

* **access-permissions:** match skeletons to roles ([076bea6](https://github.com/equinor/team-hermes-packages/commit/076bea6860d3a796d84824f7793e88eb87e80929))
* **WhatsNewPanel:** harden release parsing and recency check ([e877f4b](https://github.com/equinor/team-hermes-packages/commit/e877f4bb6eeea4906e975b836880124927fffb09))
* **WhatsNewPanel:** use local calendar dates in story and tests ([04e7a50](https://github.com/equinor/team-hermes-packages/commit/04e7a503b16e891b0dd472c81aeb7d79a794a409))

## [1.8.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.7.1...team-hermes-packages-react-v1.8.0) (2026-09-25)


### Features

* type radio support for FacetOption ([757eeb3](https://github.com/equinor/team-hermes-packages/commit/757eeb32c6979d4cc01a92c38477f1c0914b1d0b))


### Bug Fixes

* decode plus sign for roundtripping ([60700a0](https://github.com/equinor/team-hermes-packages/commit/60700a0a44a71378987e269e4afbe3bf769f09dc))
* internal reference to type ([9496468](https://github.com/equinor/team-hermes-packages/commit/94964680553cdf20ac9678e4f66f792b12b1153b))

## [1.7.1](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.7.0...team-hermes-packages-react-v1.7.1) (2026-09-18)


### Bug Fixes

* locked and hidden links in navbar ([8ae2804](https://github.com/equinor/team-hermes-packages/commit/8ae2804b9375e05b9effb391ed35676bf3ed6107))

## [1.7.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.6.0...team-hermes-packages-react-v1.7.0) (2026-09-17)


### Features

* completely disable sorting when enableSorting is false ([552325e](https://github.com/equinor/team-hermes-packages/commit/552325efd0d8c6dbb16f81ab97d394450664a4cb))
* completely disable sorting when enableSorting is false ([27016d8](https://github.com/equinor/team-hermes-packages/commit/27016d82b9d282eb29c15dd71e50dd47c336f43f))


### Bug Fixes

* add acceptString to FileUploadInput ([0f46b15](https://github.com/equinor/team-hermes-packages/commit/0f46b15a5b239b304ec2d3ae16408345ef50ff95))
* add disabled prop to FacetOption ([a7e27b3](https://github.com/equinor/team-hermes-packages/commit/a7e27b307e5617d19a6bc0346a4ff13700dcaade))
* ApplicationConfig import path ([6545c37](https://github.com/equinor/team-hermes-packages/commit/6545c37bad50d06f335db005769d21bf257914f4))
* combine FilterOperator enums causing discrepency ([073a581](https://github.com/equinor/team-hermes-packages/commit/073a581405240a33494a7866e569720e24357c87))
* navbar types export ([8bc1491](https://github.com/equinor/team-hermes-packages/commit/8bc1491619e2fc680ca71bf6c4fcb31faf47cbb5))

## [1.6.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.5.1...team-hermes-packages-react-v1.6.0) (2026-08-31)


### Features

* **navbar:** support external links in dropdown menus ([ef50fe7](https://github.com/equinor/team-hermes-packages/commit/ef50fe79ca9450d61278f110f017341293e64fc8))

## [1.5.1](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.5.0...team-hermes-packages-react-v1.5.1) (2026-08-25)


### Bug Fixes

* missing exports ([d14a355](https://github.com/equinor/team-hermes-packages/commit/d14a35549a5e81ba82db3a6ccb7f00a5d0118b2c))

## [1.5.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.4.2...team-hermes-packages-react-v1.5.0) (2026-08-24)


### Features

* include datagrid types ([5a368ae](https://github.com/equinor/team-hermes-packages/commit/5a368aea94c5c6a0c06d1a2a4104bc421d9284ef))

## [1.4.2](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.4.1...team-hermes-packages-react-v1.4.2) (2026-08-24)


### Bug Fixes

* address review comments ([4103d9c](https://github.com/equinor/team-hermes-packages/commit/4103d9c127361df913c76d2e1c208f4651d1eada))
* various minor fixes and missing exports ([da2d1be](https://github.com/equinor/team-hermes-packages/commit/da2d1befbae40a19cf17068a70ac9251e2272fc1))

## [1.4.1](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.4.0...team-hermes-packages-react-v1.4.1) (2026-08-19)


### Bug Fixes

* actually export telemetry, ErrorPanel and isApiError ([245068f](https://github.com/equinor/team-hermes-packages/commit/245068f05608d52d35dc7d2963e65fa2a0c51662))

## [1.4.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.3.1...team-hermes-packages-react-v1.4.0) (2026-08-19)


### Features

* add ErrorPanel component and docs ([9d8ef2c](https://github.com/equinor/team-hermes-packages/commit/9d8ef2cbddaa069359a8b6a9d387ba7aa66f38aa))
* add telemetry bootstrap code and docs ([520c261](https://github.com/equinor/team-hermes-packages/commit/520c2617d6ee066e364298216ecc46ede53d2c42))


### Bug Fixes

* ErrorPanel test ([d704201](https://github.com/equinor/team-hermes-packages/commit/d70420149fa1bf28df6cc98a1b107ca167cce095))

## [1.3.1](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.3.0...team-hermes-packages-react-v1.3.1) (2026-08-19)


### Bug Fixes

* remove global styles ([b9a75ec](https://github.com/equinor/team-hermes-packages/commit/b9a75ece2374e07c821ec1648761eceb68afb6f9))

## [1.3.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.2.0...team-hermes-packages-react-v1.3.0) (2026-08-19)


### Features

* add parameter to enable/disable dark mode toggle in NavBar ([493448c](https://github.com/equinor/team-hermes-packages/commit/493448cab3b5cf846d01a3643ebdcad7aeb5f537))
* add parameter to enable/disable dark mode toggle in NavBar ([27480e6](https://github.com/equinor/team-hermes-packages/commit/27480e68c522b105ba7c4e8035558d6438c5a2e3))
* npm publish, package rename + export more ([8f5be0e](https://github.com/equinor/team-hermes-packages/commit/8f5be0eb13af0545bf50363963a11df0205969ff))


### Bug Fixes

* add optional conditioning to value in menucheckboxlist ([974e9e1](https://github.com/equinor/team-hermes-packages/commit/974e9e1d669b7fba914126ccc33c2442bf9f990e))
* update dependencies in package.json and pnpm-lock.yaml ([efeef1c](https://github.com/equinor/team-hermes-packages/commit/efeef1c13353ce308df7cad4656a49234a7fee02))
* update dependencies in package.json and pnpm-lock.yaml ([4658c21](https://github.com/equinor/team-hermes-packages/commit/4658c21a46d028c20b0af8916e25b361937ffa26))

## [1.2.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.1.1...team-hermes-packages-react-v1.2.0) (2026-08-06)


### Features

* add tabs + export FileUploadInput ([8104826](https://github.com/equinor/team-hermes-packages/commit/81048263a85014143bb6f2de3bf15bc364d231fa))

## [1.1.1](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.1.0...team-hermes-packages-react-v1.1.1) (2026-07-11)


### Bug Fixes

* storybook build ([bddebc5](https://github.com/equinor/team-hermes-packages/commit/bddebc583055b0dbe2dd8f5422fa8762b28c1a09))

## [1.1.0](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.0.1...team-hermes-packages-react-v1.1.0) (2026-07-11)


### Features

* add FileUploadInput component ([61d8494](https://github.com/equinor/team-hermes-packages/commit/61d849461b4c79453f9856c59ea0d76c299b80ea))

## [1.0.1](https://github.com/equinor/team-hermes-packages/compare/team-hermes-packages-react-v1.0.0...team-hermes-packages-react-v1.0.1) (2026-07-11)


### Bug Fixes

* styling and types build errors ([9c44155](https://github.com/equinor/team-hermes-packages/commit/9c441556abef71cf17b092f6eb263f1bd61a0d71))

## 1.0.0 (2026-07-10)


### Features

* init main repo and react project ([2c6010b](https://github.com/equinor/team-hermes-packages/commit/2c6010b7f9ab474ae301eab292c315fd986da742))
* initial hooks and components ([cf3e896](https://github.com/equinor/team-hermes-packages/commit/cf3e896aba61684210ebffe32c233d56c706fbee))


### Bug Fixes

* exclude changelog and passWithNoTests ([a45def4](https://github.com/equinor/team-hermes-packages/commit/a45def462da2a5a5acc9b4211d28158a2ed97b4a))
* missing config ([d16ac6d](https://github.com/equinor/team-hermes-packages/commit/d16ac6d1f5fca899a601b9b4ec08919d8110f364))
* testing in CI ([4e0b71c](https://github.com/equinor/team-hermes-packages/commit/4e0b71c4b576254c4f300e9b8a771103776d4c1d))
